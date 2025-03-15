import pika
import subprocess
import time
import logging
import sys
import os
import json
import shutil
import requests
import re
import urllib.parse
import glob
from azure.storage.blob import BlobServiceClient
from rembg import remove
from PIL import Image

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
        logger.info(f"Wysłano plik do Azure Blob Storage: {blob_path}")
    except Exception as e:
        logger.error(f"Błąd podczas wysyłania plik do Blob Storage: {e}")

def find_latest_model_directory(base_path):
    try:
        directories = [d for d in os.listdir(base_path) if os.path.isdir(os.path.join(base_path, d))]
        directories.sort(reverse=True)
        latest_dir = directories[0] if directories else None
        return os.path.join(base_path, latest_dir) if latest_dir else None
    except Exception as e:
        logger.error(f"Błąd podczas wyszukiwania najnowszego katalogu: {e}")
        return None
    
def throw_error_room(room_id, secKey, error):
    base_url = "https://host.docker.internal:7266/api/Room/gsService/error"
    
    if isinstance(error, dict):
        error = json.dumps(error)
    
    full_url = f"{base_url}?id={room_id}&secKey={secKey}&error={urllib.parse.quote(error)}"
    
    try:
        response = requests.put(full_url, verify=False)
        
        if response.status_code == 200:
            logger.info(f"Wysłano błąd do serwera: {error}")
        else:
            logger.error(f"Błąd podczas wysyłania błędu do serwera: Status {response.status_code}, Odpowiedź: {response.text}")
    except requests.exceptions.RequestException as e:
        logger.error(f"Błąd podczas łączenia z serwerem: {e}")

def throw_error_object(object_id, secKey, error):
    base_url = "https://host.docker.internal:7266/api/Object/gsService/error"
    
    if isinstance(error, dict):
        error = json.dumps(error)
    
    full_url = f"{base_url}?id={object_id}&secKey={secKey}&error={urllib.parse.quote(error)}"
    
    try:
        response = requests.put(full_url, verify=False)
        
        if response.status_code == 200:
            logger.info(f"Wysłano błąd do serwera: {error}")
        else:
            logger.error(f"Błąd podczas wysyłania błędu do serwera: Status {response.status_code}, Odpowiedź: {response.text}")
    except requests.exceptions.RequestException as e:
        logger.error(f"Błąd podczas łączenia z serwerem: {e}")
    
def update_room_status(room_id, secKey, value):
    url = "https://host.docker.internal:7266/api/Room/gsService/modelGenerated"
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
    url = "https://host.docker.internal:7266/api/Object/gsService/modelGenerated"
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


def remove_background_from_images(image_dir):
    """
    Usuwa tło z obrazów w podanym katalogu.
    """
    image_paths = glob.glob(os.path.join(image_dir, "*.png"))
    
    for image_path in image_paths:
        try:
            with open(image_path, "rb") as f:
                input_image = Image.open(f).convert("RGBA")
                output_image = remove(input_image)
                output_image.save(image_path)
                logger.info(f"Usunięto tło: {image_path}")
        except Exception as e:
            logger.error(f"Błąd przetwarzania obrazu {image_path}: {e}")


def run_command(command):
    if command.strip().startswith("ns-process-data"):
        log_file = "/app/colmap.log"
    else:
        log_file = None
    
    temp_handler = None
    if log_file:
        temp_handler = logging.FileHandler(log_file)
        temp_handler.setLevel(logging.DEBUG)
        temp_handler.setFormatter(formatter)
        logger.addHandler(temp_handler)
    
    process = subprocess.Popen(command, shell=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    
    for line in process.stdout:
        logger.info(line.strip())
    for line in process.stderr:
        logger.error(line.strip())
    
    process.wait()

    if temp_handler:
        logger.removeHandler(temp_handler)
        temp_handler.close()
                             
    return process.returncode

def cleanup():
    shutil.rmtree("/app/outputs", ignore_errors=True)
    shutil.rmtree("/app/rooms", ignore_errors=True)
    shutil.rmtree("/app/objects", ignore_errors=True)
    os.remove("/app/colmap.log")
    shutil.rmtree("/app/generated_models", ignore_errors=True)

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
            error_json = {
                "step" : "download_blob",
                "error_code" : 1,
            }
            error = json.dumps(error_json)
            throw_error_room(id, api_key, error) if model_type == "room" else throw_error_object(id, api_key, error)
            return

        local_dir = os.path.dirname(local_file)
        output_dir = os.path.join(local_dir, "colmap_output")
        if data_type == "video":
            process_command = f"ns-process-data video --data {local_file} --output-dir {output_dir} --num-frames-target {num_frames_target}"
        elif data_type == "images":
            process_command = f"ns-process-data images --data {local_dir} --output-dir {output_dir} --num-frames-target {num_frames_target}" # nie przetestowane

        matched_percentage = []
        colmap_counter = 0

        if model_type == "room":
            while colmap_counter < 3:
                logger.info(f"Uruchamiam ns-process-data, próba {colmap_counter + 1}: {process_command}")
                exit_code_colmap = run_command(process_command)
                if exit_code_colmap != 0:
                    logger.error(f"ns-process-data zakończyło się błędem, kod: {exit_code_colmap}")
                    error_json = {
                        "step" : "ns-process-data",
                        "error_code" : exit_code_colmap,
                    }
                    error = json.dumps(error_json)
                    throw_error_room(id, api_key, error) if model_type == "room" else throw_error_object(id, api_key, error)
                    cleanup()
                    return
                
                with open("/app/colmap.log", "r", encoding="utf-8") as log_file:
                    for line in log_file:
                        match = re.search(r'(\d+\.\d+)%', line)
                        if match:
                            matched_percentage.append(float(match.group(1)))
                            break
                os.remove("/app/colmap.log")
                if max(matched_percentage) >= 50:
                    break
                colmap_counter += 1
            
            if max(matched_percentage) < 50:
                logger.error(f"ns-process-data zakończyło się błędem, dopasowanie wyniosło {max(matched_percentage)}%")
                error_json = {
                    "step" : "ns-process-data",
                    "error_code" : 1,
                    "matched_percentage" : max(matched_percentage)
                }
                error = json.dumps(error_json)
                throw_error_room(id, api_key, error) if model_type == "room" else throw_error_object(id, api_key, error)
                cleanup()
                return
        elif model_type == "object":
            process_command = f"ns-process-data video --data {local_file} --output-dir {output_dir} --num-frames-target {num_frames_target} --skip-colmap"
            logger.info(f"Uruchamiam ns-process-data images: {process_command}")
            exit_code_colmap = run_command(process_command)
            if exit_code_colmap != 0:
                logger.error(f"ns-process-data zakończyło się błędem, kod: {exit_code_colmap}")
                error_json = {
                    "step" : "ns-process-data images",
                    "error_code" : exit_code_colmap,
                }
                error = json.dumps(error_json)
                throw_error_room(id, api_key, error) if model_type == "room" else throw_error_object(id, api_key, error)
                cleanup()
                return
            images_path = os.path.join(output_dir, "images")
            remove_background_from_images(images_path)

            process_command = f"ns-process-data images --data {images_path} --output-dir {output_dir}"
            while colmap_counter < 3:
                logger.info(f"Uruchamiam ns-process-data, próba {colmap_counter + 1}: {process_command}")
                exit_code_colmap = run_command(process_command)
                if exit_code_colmap != 0:
                    logger.error(f"ns-process-data zakończyło się błędem, kod: {exit_code_colmap}")
                    error_json = {
                        "step" : "ns-process-data",
                        "error_code" : exit_code_colmap,
                    }
                    error = json.dumps(error_json)
                    throw_error_room(id, api_key, error) if model_type == "room" else throw_error_object(id, api_key, error)
                    cleanup()
                    return
                
                with open("/app/colmap.log", "r", encoding="utf-8") as log_file:
                    for line in log_file:
                        match = re.search(r'(\d+\.\d+)%', line)
                        if match:
                            matched_percentage.append(float(match.group(1)))
                            break
                os.remove("/app/colmap.log")
                if max(matched_percentage) >= 50:
                    break
                colmap_counter += 1

            if max(matched_percentage) < 50:
                logger.error(f"ns-process-data zakończyło się błędem, dopasowanie wyniosło {max(matched_percentage)}%")
                error_json = {
                    "step" : "ns-process-data",
                    "error_code" : 1,
                    "matched_percentage" : max(matched_percentage)
                }
                error = json.dumps(error_json)
                throw_error_room(id, api_key, error) if model_type == "room" else throw_error_object(id, api_key, error)
                cleanup()
                return
        
        logger.info("ns-process-data zakończone sukcesem.")

        if model_type == "room":
            blob_path_thumbnail = f"rooms/{id}/{id}.png"
            generated_model_thumbnail_path = f"/app/rooms/{id}/colmap_output/images/frame_00001.png"
            upload_to_blob(container_name, generated_model_thumbnail_path, blob_path_thumbnail)
        elif model_type == "object":
            blob_path_thumbnail = f"objects/{id}/{id}.png"
            generated_model_thumbnail_path = f"/app/objects/{id}/colmap_output/images/frame_00001.png"
            upload_to_blob(container_name, generated_model_thumbnail_path, blob_path_thumbnail)

        train_command = f"ns-train splatfacto --data {output_dir} --max-num-iterations {max_num_iterations} --viewer.quit-on-train-completion True"

        logger.info(f"Uruchamiam ns-train: {train_command}")

        exit_code_train = run_command(train_command)
        if exit_code_train != 0:
            logger.error(f"ns-train zakończyło się błędem, kod: {exit_code_train}")
            error_json = {
                "step" : "ns-train",
                "error_code" : exit_code_train,
            }

            error = json.dumps(error_json)
            throw_error_room(id, api_key, error) if model_type == "room" else throw_error_object(id, api_key, error)
            cleanup()
            return

        logger.info("ns-train zakończone sukcesem.")

        model_path = find_latest_model_directory("/app/outputs/colmap_output/splatfacto")
        if model_path:
            logger.info(f"Najbardziej aktualny model: {model_path}")

        export_command = f"ns-export gaussian-splat --load-config {model_path}/config.yml --output-dir /app/generated_models --output-filename {id}.ply"
        logger.info(f"Uruchamiam ns-export: {export_command}")
        exit_code_export = run_command(export_command)
        if exit_code_export != 0:
            logger.error(f"ns-export zakończyło się błędem, kod: {exit_code_export}")
            error_json = {
                "step" : "ns-export",
                "error_code" : exit_code_export,
            }
            error = json.dumps(error_json)
            throw_error_room(id, api_key, error) if model_type == "room" else throw_error_object(id, api_key, error)
            cleanup()
            return
        
        logger.info("ns-export zakończone sukcesem.")
        
        generated_model_path = f"/app/generated_models/{id}"

        logger.info("Konwertuję model do formatu SPLAT...")
        convert_command = f"python convert.py {generated_model_path}.ply --output {generated_model_path}.splat"
        exit_code_convert = run_command(convert_command)
        if exit_code_convert != 0:
            logger.error(f"Konwersja modelu zakończyła się błędem, kod: {exit_code_convert}")
            error_json = {
                "step" : "convert",
                "error_code" : exit_code_convert,
            }
            error = json.dumps(error_json)
            throw_error_room(id, api_key, error) if model_type == "room" else throw_error_object(id, api_key, error)
            cleanup()
            return
        
        generated_model_path = f"/app/generated_models/{id}.splat"

        if model_type == "room":
            blob_path = f"rooms/{id}/{id}.splat"
            upload_to_blob(container_name, generated_model_path, blob_path)
            update_room_status(id, api_key, True)
        elif model_type == "object":
            blob_path = f"objects/{id}/{id}.splat"
            upload_to_blob(container_name, generated_model_path, blob_path)
            update_object_status(id, api_key, True)

        cleanup()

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
