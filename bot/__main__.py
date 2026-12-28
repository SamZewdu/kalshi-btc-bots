import sys
cmd = sys.argv[1] if len(sys.argv) > 1 else ""
if cmd == "paper":
    from .paper import only_one, run
    only_one()
    try: run(float(sys.argv[2]) if len(sys.argv) > 2 else None)
    except KeyboardInterrupt: print("\nStopped.")
elif cmd == "backtest":
    from .backtest import run; run()
elif cmd == "chart":
    from .chart import run; run("--no-open" not in sys.argv)
elif cmd == "view":
    from .view import run
    try: run("--no-open" not in sys.argv)
    except KeyboardInterrupt: print("\nStopped.")
elif cmd == "report":
    from .report import run; run()
else: print("uv run python -m bot paper      live prices, pretend money\nuv run python -m bot view       see every bot and bet in your browser\nuv run python -m bot backtest   replay the past with your settings\nuv run python -m bot chart      the same as charts you can play with\nuv run python -m bot report     graphs of the pretend trades so far, in Obsidian")
