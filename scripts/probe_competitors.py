import importlib.metadata as md
import inspect

for pkg, mod in (("toon-format", "toon_format"), ("jton", "jton")):
    print("=" * 70)
    print(pkg, "version:", md.version(pkg))
    m = __import__(mod)
    print("module:", m.__file__)
    print("public:", [n for n in dir(m) if not n.startswith("_")])
    for n in dir(m):
        if n.startswith("_"):
            continue
        o = getattr(m, n)
        if inspect.isfunction(o) or inspect.isbuiltin(o) or inspect.isclass(o):
            try:
                print(f"  {n}{inspect.signature(o)}")
            except (ValueError, TypeError):
                print(f"  {n}(?)")
    doc = (m.__doc__ or "").strip().splitlines()[:6]
    print("doc:", doc)

print("=" * 70)
import jton
for probe in ("dumps", "loads", "encode", "decode", "to_jton", "from_jton", "ZenGrid",
              "zen_grid", "encode_table", "decode_table", "TabularEncoder"):
    if hasattr(jton, probe):
        print("jton has", probe)
