"""Offline analysis of the published Entropy42 experimental records.

The package reads only files that are committed to the repository
(``results/public/``, ``datasets/``) and never touches the network, a model
endpoint or a live trial store.  Every number it prints is derived from those
records; nothing is modelled, extrapolated or filled in from memory.

Modules
-------
``pricing``
    The pricing regimes and the cost formula.
``records``
    Loading and normalising the published trial stores and attempt logs.
``analysis``
    The computations: correctness, compression, cost per correct answer and the
    out-of-distribution family breakdown.
``run_analysis``
    The command-line entry point that prints the tables.
"""

__all__ = ["analysis", "pricing", "records"]
