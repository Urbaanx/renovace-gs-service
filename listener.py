import pika
import subprocess
import time
import logging
import sys

logger = logging.getLogger()
logger.setLevel(logging.DEBUG)

console_handler = logging.StreamHandler(sys.stdout)
console_handler.setLevel(logging.INFO)
formatter = logging.Formatter('%(asctime)s - %(message)s')
console_handler.setFormatter(formatter)
logger.addHandler(console_handler)

file_handler = logging.FileHandler('/app/listener.log')
file_handler.setLevel(logging.DEBUG)
file_handler.setFormatter(formatter)
logger.addHandler(file_handler)

def connect_to_rabbitmq():
    retries = 5
    while retries:
        try:
            logger.info("Connecting to RabbitMQ...")
            connection = pika.BlockingConnection(pika.ConnectionParameters(host='rabbitmq'))
            logger.info("Connected to RabbitMQ") 
            return connection
        except pika.exceptions.AMQPConnectionError:
            logger.warning("RabbitMQ niedostępny, ponawianie próby połączenia...")
            time.sleep(5)
            retries -= 1
    raise Exception("Nie udało się połączyć z RabbitMQ")

logger.info("Starting listener...")
connection = connect_to_rabbitmq()
channel = connection.channel()

logger.info("Declaring queue...")
channel.queue_declare(queue='nerfstudio_commands')

def run_command(command):
    process = subprocess.Popen(command, shell=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    
    for line in process.stdout:
        logger.info(line.strip())
    for line in process.stderr:
        logger.error(line.strip())
    
    process.wait()
    return process.returncode

def callback(ch, method, properties, body):
    command = body.decode('utf-8')
    logger.info(f"Received command: {command}")

    try:
        exit_code = run_command(command)
        if exit_code != 0:
            logger.error(f"Command exited with code {exit_code}")
    except Exception as e:
        logger.error(f"Command execution failed: {e}")

logger.info("Waiting for messages...")
channel.basic_consume(queue='nerfstudio_commands', on_message_callback=callback, auto_ack=True)
channel.start_consuming()
