import pika
import subprocess
import time
import logging
import sys
import os
import json
import shutil
import requests
from azure.storage.blob import BlobServiceClient

AZURE_STORAGE_CONNECTION_STRING = os.environ.get("AZURE_STORAGE_CONNECTION_STRING")
LOCAL_STORAGE_ROOT = "/app"

blob_service_client = BlobServiceClient.from_connection_string(AZURE_STORAGE_CONNECTION_STRING)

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

def download_blob(container_name, blob_path):
    try:
        local_file_path = os.path.join(LOCAL_STORAGE_ROOT, blob_path)
        local_dir = os.path.dirname(local_file_path)

        os.makedirs(local_dir, exist_ok=True)
        
        blob_client = blob_service_client.get_blob_client(container=container_name, blob=blob_path)
        
        with open(local_file_path, "wb") as download_file:
            download_file.write(blob_client.download_blob().readall())
        
        logger.info(f"Pobrano plik: {blob_path} -> {local_file_path}")
        return local_file_path
    except Exception as e:
        logger.error(f"Błąd pobierania pliku {blob_path}: {e}")
        return None
    
def upload_to_blob(container_name, local_file_path, blob_path):
    try:
        blob_client = blob_service_client.get_blob_client(container=container_name, blob=blob_path)
        with open(local_file_path, "rb") as data:
            blob_client.upload_blob(data, overwrite=True)
        logger.info(f"Wysłano model do Azure Blob Storage: {blob_path}")
    except Exception as e:
        logger.error(f"Błąd podczas wysyłania modelu do Blob Storage: {e}")

def find_latest_model_directory(base_path):
    try:
        directories = [d for d in os.listdir(base_path) if os.path.isdir(os.path.join(base_path, d))]
        directories.sort(reverse=True)
        latest_dir = directories[0] if directories else None
        return os.path.join(base_path, latest_dir) if latest_dir else None
    except Exception as e:
        logger.error(f"Błąd podczas wyszukiwania najnowszego katalogu: {e}")
        return None
    
def update_room_status(room_id, secKey, value):
    url = "https://host.docker.internal:7266/api/Room/gsService"
    params = {
        "id": room_id,
        "secKey": secKey,
        "value": value
    }
    try:
        response = requests.put(url, params=params, verify=False)
        if response.status_code == 200:
            logger.info(f"Zaktualizowano status pokoju {room_id} na {value}")
        else:
            logger.error(f"Błąd podczas aktualizacji statusu pokoju {room_id}")
    except requests.exceptions.RequestException as e:
        logger.error(f"Błąd podczas łączenia z serwerem: {e}")

def update_object_status(object_id, secKey, value):
    url = "https://host.docker.internal:7266/api/Object/gsService"
    params = {
        "id": object_id,
        "secKey": secKey,
        "value": value
    }
    try:
        response = requests.put(url, params=params, verify=False)
        if response.status_code == 200:
            logger.info(f"Zaktualizowano status obiektu {object_id} na {value}")
        else:
            logger.error(f"Błąd podczas aktualizacji statusu obiektu {object_id}")
    except requests.exceptions.RequestException as e:
        logger.error(f"Błąd podczas łączenia z serwerem: {e}")


def run_command(command):
    process = subprocess.Popen(command, shell=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    
    for line in process.stdout:
        logger.info(line.strip())
    for line in process.stderr:
        logger.error(line.strip())
    
    process.wait()
    return process.returncode

def callback(ch, method, properties, body):
    """
    Obsługuje wiadomości RabbitMQ, pobiera plik z Azure Blob Storage i uruchamia procesowanie, a następnie trening.
    """
    try:
        message = json.loads(body)

        container_name = message.get("userId")
        id = message.get("id")
        blob_path = message.get("blob_path")
        data_type = message.get("data_type")
        model_type = message.get("model_type")
        num_frames_target = message.get("num_frames_target", 300)
        max_num_iterations = message.get("max_num_iterations", 25000)
        api_key = os.environ.get("API_KEY")

        if not container_name or not blob_path:
            logger.error("Brak wymaganych pól w wiadomości.")
            return

        logger.info(f"Otrzymano żądanie przetwarzania danych: {blob_path}")

        local_file = download_blob(container_name, blob_path)
        if not local_file:
            logger.error("Nie udało się pobrać pliku, anulowanie procesu.")
            return

        local_dir = os.path.dirname(local_file)
        output_dir = os.path.join(local_dir, "colmap_output")
        if data_type == "video":
            process_command = f"ns-process-data video --data {local_file} --output-dir {output_dir} --num-frames-target {num_frames_target}"
        elif data_type == "images":
            process_command = f"ns-process-data images --data {local_dir} --output-dir {output_dir} --num-frames-target {num_frames_target}" # nie przetestowane
        logger.info(f"Uruchamiam ns-process-data: {process_command}")

        exit_code = run_command(process_command)
        if exit_code != 0:
            logger.error(f"ns-process-data zakończyło się błędem, kod: {exit_code}")
            return

        logger.info("ns-process-data zakończone sukcesem.")

        train_command = f"ns-train splatfacto --data {output_dir} --max-num-iterations {max_num_iterations} --viewer.quit-on-train-completion True"

        logger.info(f"Uruchamiam ns-train: {train_command}")

        exit_code = run_command(train_command)
        if exit_code != 0:
            logger.error(f"ns-train zakończyło się błędem, kod: {exit_code}")
            return

        logger.info("ns-train zakończone sukcesem.")

        model_path = find_latest_model_directory("/app/outputs/colmap_output/splatfacto")
        if model_path:
            logger.info(f"Najbardziej aktualny model: {model_path}")

        export_command = f"ns-export gaussian-splat --load-config {model_path}/config.yml --output-dir /app/generated_models --output-filename {id}.ply"
        logger.info(f"Uruchamiam ns-export: {export_command}")
        exit_code = run_command(export_command)
        if exit_code != 0:
            logger.error(f"ns-export zakończyło się błędem, kod: {exit_code}")
            return
        
        logger.info("ns-export zakończone sukcesem.")
        
        generated_model_path = f"/app/generated_models/{id}"

        logger.info("Konwertuję model do formatu SPLAT...")
        convert_command = f"python convert.py {generated_model_path}.ply --output {generated_model_path}.splat"
        exit_code = run_command(convert_command)
        if exit_code != 0:
            logger.error(f"Konwersja modelu zakończyła się błędem, kod: {exit_code}")
            return
        
        generated_model_path = f"/app/generated_models/{id}.splat"

        if model_type == "room":
            blob_path = f"rooms/{id}/{id}.splat"
            blob_path_thumbnail = f"rooms/{id}/{id}.png"
            generated_model_thumbnail_path = f"/app/rooms/{id}/colmap_output/images/frame_00001.png"
            upload_to_blob(container_name, generated_model_path, blob_path)
            upload_to_blob(container_name, generated_model_thumbnail_path, blob_path_thumbnail)
            update_room_status(id, api_key, True)
        elif model_type == "object":
            blob_path = f"objects/{id}/{id}.splat"
            blob_path_thumbnail = f"objects/{id}/{id}.png"
            generated_model_thumbnail_path = f"/app/objects/{id}/colmap_output/images/frame_00001.png"
            upload_to_blob(container_name, generated_model_path, blob_path)
            upload_to_blob(container_name, generated_model_thumbnail_path, blob_path_thumbnail)
            update_object_status(id, api_key, True)

        shutil.rmtree("/app/generated_models", ignore_errors=True)
        shutil.rmtree("/app/outputs", ignore_errors=True)
        shutil.rmtree("/app/rooms", ignore_errors=True) if model_type == "room" else shutil.rmtree("/app/objects", ignore_errors=True)

    except json.JSONDecodeError:
        logger.error("Nie udało się sparsować wiadomości JSON.")
    except Exception as e:
        logger.error(f"Wystąpił błąd: {e}")


logger.info("Starting listener...")
connection = connect_to_rabbitmq()
channel = connection.channel()

logger.info("Declaring queue...")
channel.queue_declare(queue='nerfstudio_commands')

logger.info("Waiting for messages...")
channel.basic_consume(queue='nerfstudio_commands', on_message_callback=callback, auto_ack=True)
channel.start_consuming()
