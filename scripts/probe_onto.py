import importlib.metadata as md
import inspect

print("onto", md.version("onto"))
import onto
print([n for n in dir(onto) if not n.startswith("_")])
for n in ("dumps", "loads"):
    print(n, inspect.signature(getattr(onto, n)))
src = inspect.getsource(onto.serializer)
print(src[:3000])
