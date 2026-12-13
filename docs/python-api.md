# Python API

All public functions are available from the top-level package:

```python
from entropy42 import optimize, compress, decompress, Result, Entropy42Error
```

## `optimize`

```python
result = optimize(data, *, format="auto", tokenizer="cl100k", question=None) -> Result
```

Tries each supported representation, verifies exact round-trip, and returns the one with the
fewest prompt tokens.

**Parameters:**

- `data` -- a list of dicts (flat scalar table).
- `format` -- `"auto"` (default) for the selector, or a specific format name.
- `tokenizer` -- tiktoken encoding name (default `"cl100k"`).
- `question` -- optional. When given, `input_tokens` is the token count of the full comprehension prompt (`entropy42.prompt.assemble_prompt(payload, legend, question)`), so representation costs are comparable for a specific query; the selection itself still minimises prompt tokens and does not use the question to predict accuracy.

**Returns:** a `Result` object.

## `compress`

```python
result = compress(data, format="offu_v2") -> Result
```

Encodes `data` with the named codec. Supported names: `"offu_v2"`, `"csv"`, `"json"`, plus
experimental names (`"cic"`, `"offu_v3"`, `"delta"`, `"dict"`, `"rle"`, `"compact"`).

Raises `Entropy42Error` if the codec refuses the input (e.g. mixed types, non-scalar values).

## `decompress`

```python
data = decompress(payload, format="offu_v2") -> list[dict]
```

Decodes `payload` back to the original table. The `format` must match the codec used to
compress.

## `Result`

| Attribute | Type | Description |
|---|---|---|
| `format` | `str` | The codec name that produced this result |
| `payload` | `str` | The encoded text |
| `legend` | `str` | Decoder legend (empty for CSV/JSON) |
| `input_tokens` | `int` | Token count of the payload |
| `source_tokens` | `int` | Token count of the original minified JSON |
| `ratio` | `float` | `source_tokens / input_tokens` (>1 means cheaper than JSON) |
| `selection` | `dict` | Per-candidate token counts and round-trip status |
| `experimental` | `bool` | `True` if the codec is experimental |
| `tokenizer` | `str` | The tiktoken encoding used |

## `Entropy42Error`

Raised when a codec refuses input, a round-trip fails, or a format name is unknown. All
public errors derive from this class.

## Tokenizer

The default tokenizer is `cl100k_base` (used by GPT-4, GPT-3.5-turbo, text-embedding-3).
Other OpenAI encodings are supported:

```python
result = optimize(data, tokenizer="o200k")
```

Supported: any encoding recognised by `tiktoken.get_encoding()`.

## Experimental codecs

Codecs marked experimental (`result.experimental == True`) have not been evaluated in the
full benchmark suite and may fail on adversarial inputs or unusual schemas. They are
available for research use but should not be relied on in production without independent
validation.

See [Codecs](codecs.md) for the full list and the rationale for not exposing the
E24-B hybrid/numerical variants.