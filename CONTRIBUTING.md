# Contributing

ReadFirst is a Python command-line tool. Keep its core offline and limited to the Python standard library. Optional analyzers may invoke tools already installed by the user; do not install them automatically.

Before submitting a change:

1. Add focused tests for new behavior.
2. Run `python -m unittest discover -s tests`.
3. Check that README and documentation describe actual behavior.
4. Do not change benchmark results or claim measurements without running the repository benchmark and recording its method and output.

Keep changes narrow and preserve existing output formats and defaults unless a change is explicitly intended. Do not include credentials or private project data in tests, examples, reports, or issues.
