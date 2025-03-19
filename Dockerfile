FROM ghcr.io/nerfstudio-project/nerfstudio:latest

RUN python3 -m pip install --no-cache-dir pika
RUN python3 -m pip install --no-cache-dir azure.storage.blob
RUN python3 -m pip install --no-cache-dir requests
RUN python3 -m pip install --no-cache-dir "rembg[gpu]"
RUN python3 -m pip uninstall -y onnxruntime-gpu
RUN python3 -m pip install --no-cache-dir onnxruntime==1.18.1
COPY listener.py /app/listener.py
COPY convert.py /app/convert.py

WORKDIR /app

CMD ["python3", "listener.py"]
