import sys
from datetime import date
from agent.contract import Request
from agent.macro.handle import handle

def main(model=None):
    while True:
        q = input("\nQuestion (blank to quit): ").strip()
        if not q:
            break
        r = handle(Request(q, (), date.today()), model=model)
        print("\n" + r.text)
        for row in r.rows:
            print("  row:", {k: row[k] for k in ("tool", "metric", "display") if k in row})
        for c in r.citations:
            print("  cite:", c.id)
        for g in r.gaps:
            print("  gap:", g.kind, g.name)

if __name__ == "__main__":
    main()
