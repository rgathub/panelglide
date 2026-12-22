#!/bin/bash -eu
# Builds the fuzz targets in fuzz/ into $OUT. ClusterFuzzLite runs this inside the image built from the Dockerfile next to it.
python3 -m pip install --require-hashes -r requirements/fuzz.txt
export PYTHONPATH=$PWD/src

for fuzzer in fuzz/*_fuzzer.py; do
  # Its PyInstaller does not find these parts of NumPy itself
  compile_python_fuzzer "$fuzzer" --paths src --collect-submodules numpy._core
done

python3 fuzz/make_seeds.py "$OUT"
