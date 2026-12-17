# Etalon Python companion

This package provides a CLI and Python models for local optical-network
simulation. The wheel includes the pure-Python path, not the native C
library. The status command reports whether the optional library loaded.

From the repository root:

```sh
python -m venv .venv
.venv/bin/python -m pip install ./bindings/python
.venv/bin/etalon-cli status
.venv/bin/etalon-cli gn-sim --spans 2
```

The Gaussian-noise results are modeled estimates, not measurements from live
hardware. Build the separate C engine from the repository if you need native
integration.
