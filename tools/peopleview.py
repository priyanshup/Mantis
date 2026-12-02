"""The people command line: list everyone, or show one person with their follow-ups (the part of tools/people.py that needs tools/followups.py).

    python tools/people.py                 list everyone with role
    python tools/people.py show NAME       one person: fields, follow-ups, steps waiting on them

`python tools/people.py` runs this file, so the command is unchanged. It lives apart so that people.py, which holds the data, imports nothing from followups.py,
which imports people.py (the cycle followups <-> people, broken on 2026-12-02).
"""
import sys; sys.dont_write_bytecode = True  # keep __pycache__ out of OneDrive
import people
import followups


def main(a):
    ps = people.load()
    if not a:
        for p in ps:
            print(f"{p['name']}: {p['role'] or '-'}")
    elif a[0] == "show" and len(a) > 1:
        p = people.find(" ".join(a[1:]), ps)
        if not p:
            sys.exit("No such person in people.md")
        print(p["name"])
        for k, v in p["fields"].items():
            print(f"  {k}: {v}")
        for f in followups.for_person(p["name"]):
            print(f"  follow-up: {f['topic']} (since {f['created']}, raised {len(f['raised'])}x)")


if __name__ == "__main__":
    main(sys.argv[1:])
