FROM ghcr.io/nerfstudio-project/nerfstudio:latest

RUN python3 -m pip install --no-cache-dir pika

COPY listener.py /app/listener.py

WORKDIR /app

CMD ["python3", "listener.py"]
