#!/bin/bash
# Start Jupyter Notebook
conda run --no-capture-output -n gaussian_splatting jupyter notebook --ip=0.0.0.0 --port=8888 --allow-root
# Start Flask (currently not using because Flask API is not ready yet)
# conda run --no-capture-output -n gaussian_splatting python /root/app/app.py
