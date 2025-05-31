FROM ghcr.io/nerfstudio-project/nerfstudio:latest

RUN python3 -m pip install --no-cache-dir pika
RUN python3 -m pip install --no-cache-dir azure.storage.blob
RUN python3 -m pip install --no-cache-dir requests
RUN python3 -m pip install --no-cache-dir "rembg[gpu]"
RUN python3 -m pip uninstall -y onnxruntime-gpu
RUN python3 -m pip install --no-cache-dir onnxruntime==1.18.1
RUN python3 -m pip install --no-cache-dir celery
RUN python3 -m pip install --no-cache-dir kombu
COPY listener.py /app/listener.py
COPY convert.py /app/convert.py
COPY celery_app.py /app/celery_app.py
COPY celery_serializer.py /app/celery_serializer.py
COPY tasks.py /app/tasks.py

WORKDIR /app

CMD ["celery", "-A", "celery_app", "worker", "--concurrency=1", "--loglevel=info", "-Q", "nerfstudio_commands"]
