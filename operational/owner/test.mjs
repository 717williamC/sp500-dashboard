import {test} from "node:test";
import assert from "node:assert/strict";
import {SignJWT, generateKeyPair} from "jose";
import {handle} from "./worker.mjs";
const {privateKey, publicKey} = await generateKeyPair("RS256");
const env = {OWNER_HOST:"indexscope-v2.example.workers.dev", ACCESS_AUD:"app1",
  ACCESS_ISSUER:"https://example.cloudflareaccess.com", OWNER_EMAIL:"owner@example.invalid",
  ASSETS:{fetch(r){
    assert.equal(r.headers.has("cookie"),false);
    assert.equal(r.headers.has("Cf-Access-Jwt-Assertion"),false);
    return new Response(r.url);
  }}};
async function sign(extra={}) {
  return new SignJWT({type:"app",email:env.OWNER_EMAIL,iss:env.ACCESS_ISSUER,
    sub:"owner",aud:[env.ACCESS_AUD],exp:Math.floor(Date.now()/1000)+300,...extra})
    .setIssuedAt().setProtectedHeader({alg:"RS256"}).sign(privateKey);
}
const good = await sign();
const archive = "/versions/"+"a".repeat(64)+"/index.html";
function read(path, token=good, host=env.OWNER_HOST, method="GET") {
  return handle(new Request("https://"+host+path,{method,headers:{
    "Cf-Access-Jwt-Assertion":token, cookie:"private=test"}}),env,()=>publicKey);
}
test("authorized root and history, no caching or query forwarding",async()=>{
  for (const path of ["/","/index.html",archive]) {
    const r=await read(path+"?private=1");
    assert.equal(r.status,200);
    assert.match(r.headers.get("cache-control"),/no-store/);
    assert.equal(await r.text(),"https://"+env.OWNER_HOST+(path==="/"?"/index.html":path));
  }
});
test("missing, forged, wrong identity, expired and cross-application tokens fail closed",async()=>{
  for (const token of ["",good+"x",...await Promise.all([{exp:1},{type:"service"},
    {iss:"https://wrong.invalid"},{aud:"other"},{email:"other@example.invalid"}].map(sign))]) {
    for (const p of ["/",archive]) assert.equal((await read(p,token)).status,403);
  }
});
test("no previews, writes, exports or source",async()=>{
  for(const p of ["/.active","/models.json","/worker.mjs","/versions/foo/index.html"])
    assert.equal((await read(p)).status,403);
  assert.equal((await read("/",good,"preview.example.workers.dev")).status,403);
  assert.equal((await read("/",good,env.OWNER_HOST,"POST")).status,403);
  assert.equal(await (await read("/",good,env.OWNER_HOST,"HEAD")).text(),"");
});
