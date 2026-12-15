"""Descriptive leaderboard transitions, never realized returns."""


def changes(old, new):
    result = {}
    for model, weights in new["weights"].items():
        before, after = old["top"][model], new["top"][model]
        rows = []
        for ticker in dict.fromkeys(after + before):

            def place(board):
                return board.index(ticker) + 1 if ticker in board else None

            a, b = place(before), place(after)
            delta = {}
            for factor, weight in weights.items():
                x, y = (r["ranks"].get(ticker, {}).get(factor) for r in (old, new))
                delta[factor] = (
                    None if None in (x, y) else round((y - x) * weight / 100, 4)
                )
            rows.append(dict(ticker=ticker, prior=a, current=b, contributions=delta))
        result[model] = rows
    return dict(start=old["date"], end=new["date"], models=result)
