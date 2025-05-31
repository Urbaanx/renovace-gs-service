import pika
import os
import time
from tasks import process_message

def main():
    credentials = pika.PlainCredentials(
        os.environ.get("RABBITMQ_USER"),
        os.environ.get("RABBITMQ_PASSWORD")
    )
    while True:
        try: 
            connection = pika.BlockingConnection(
                pika.ConnectionParameters(
                    host=os.environ.get("RABBITMQ_HOST"),
                    credentials=credentials,
                    heartbeat=60,
                    blocked_connection_timeout=300
                )
            )
            channel = connection.channel()
            channel.queue_declare(queue='nerfstudio_raw', durable=True, exclusive=False, auto_delete=False)

            def callback(ch, method, properties, body):
                process_message.apply_async(args=[body.decode()], queue='nerfstudio_commands')
                ch.basic_ack(delivery_tag=method.delivery_tag)

            channel.basic_qos(prefetch_count=1)
            channel.basic_consume(queue='nerfstudio_raw', on_message_callback=callback, auto_ack=False)
            print(" [*] Waiting for messages. To exit press CTRL+C")
            channel.start_consuming()
        except Exception as e:
            print(f"Connection lost: {e}, reconnections...")
            time.sleep(5)

if __name__ == '__main__':
    main()