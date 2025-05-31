from celery import Celery
from kombu import Queue, Exchange
from urllib.parse import quote
import os

user = os.environ.get('RABBITMQ_USER')
password = os.environ.get('RABBITMQ_PASSWORD', "")
host = os.environ.get('RABBITMQ_HOST')

app = Celery(
    'gs-service',
    broker=f'amqp://{user}:{password}@{host}:5672//',
    backend='rpc://',
    include=['tasks']
)

app.conf.task_queues = [
    Queue(
        'nerfstudio_commands',
        Exchange('nerfstudio_commands', type='direct', durable=True, auto_delete=False),
        routing_key='nerfstudio_commands',
        durable=True,
        exclusive=False,
        auto_delete=False,
        queue_arguments=None
    )
]
app.conf.task_default_queue = 'nerfstudio_commands'
app.conf.task_default_exchange = 'nerfstudio_commands'
app.conf.task_default_exchange_type = 'direct'
app.conf.task_default_routing_key = 'nerfstudio_commands'