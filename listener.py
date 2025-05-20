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
import zipfile
from azure.storage.blob import BlobServiceClient
from rembg import remove, new_session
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
    global connection
    credentials = pika.PlainCredentials(os.environ.get("RABBITMQ_USER"), os.environ.get("RABBITMQ_PASSWORD"))
    while retries:
        try:
            logger.info("Connecting to RabbitMQ...")
            connection = pika.BlockingConnection(pika.ConnectionParameters(host='20.215.203.12', heartbeat=3600, credentials=credentials))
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
    base_url = "https://renovace-api.ais.pl/api/Room/gsService/error"
    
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
    base_url = "https://renovace-api.ais.pl/api/Object/gsService/error"
    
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
    url = "https://renovace-api.ais.pl/api/Room/gsService/modelGenerated"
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
    url = "https://renovace-api.ais.pl/api/Object/gsService/modelGenerated"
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
    image_paths = []
    image_paths.extend(glob.glob(os.path.join(image_dir, "*.png")))
    image_paths.extend(glob.glob(os.path.join(image_dir, "*.jpg")))
    image_paths.extend(glob.glob(os.path.join(image_dir, "*.jpeg")))

    rembg_session = new_session()
    
    for image_path in image_paths:
        try:
            with open(image_path, "rb") as f:
                input_image = Image.open(f).convert("RGBA")
                output_image = remove(input_image, session=rembg_session)
                output_path = os.path.splitext(image_path)[0] + ".png"
                output_image.save(output_path)
                if output_path != image_path:
                    os.remove(image_path)
                logger.info(f"Usunięto tło: {image_path} -> {output_path}")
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
    if os.path.exists("/app/colmap.log"):
        os.remove("/app/colmap.log")
    shutil.rmtree("/app/generated_models", ignore_errors=True)

def extract_and_rename_images(zip_file_path, local_dir):
    extract_dir = os.path.join(local_dir, "extracted")
    os.makedirs(extract_dir, exist_ok=True)
    
    with zipfile.ZipFile(zip_file_path, "r") as zip_ref:
        zip_ref.extractall(extract_dir)
    
    image_files = []
    for ext in ['.png', '.jpg', '.jpeg']:
        image_files.extend(glob.glob(os.path.join(extract_dir, f"*{ext}")))
        image_files.extend(glob.glob(os.path.join(extract_dir, f"**/*{ext}"), recursive=True))
    
    if not image_files:
        logger.warning(f"No image files found in the extracted ZIP: {zip_file_path}")
        return extract_dir
        
    image_files = sorted(image_files)
    
    renamed_files = {}
    
    for i, img_path in enumerate(image_files, 1):
        try:
            if img_path not in renamed_files:
                img_dir = os.path.dirname(img_path)
                new_filename = f"frame_{i:05d}.png"
                new_path = os.path.join(img_dir, new_filename)
                
                with Image.open(img_path) as img:
                    if img.mode == 'RGBA':
                        rgba_img = img
                    elif img.mode == 'RGB':
                        rgba_img = img.convert('RGBA')
                    elif img.mode == 'P' and 'transparency' in img.info:
                        rgba_img = img.convert('RGBA')
                    else:
                        rgba_img = img.convert('RGBA')
                    
                    rgba_img.save(new_path, format='PNG')
                    
                    renamed_files[img_path] = new_path
                    
                    logger.info(f"Zmieniono nazwę: {os.path.basename(img_path)} -> {new_filename}")
                
                if new_path != img_path and os.path.exists(new_path):
                    try:
                        os.remove(img_path)
                    except Exception as remove_error:
                        logger.warning(f"Could not remove original file {img_path}: {remove_error}")
        except Exception as e:
            logger.error(f"Error processing image {img_path}: {e}")
    
    return extract_dir

def convert_to_jpeg(image_path):
    try:
        with Image.open(image_path) as img:
            img = img.convert("RGB")
            img.thumbnail((640, 360))
            jpeg_path = os.path.splitext(image_path)[0] + ".jpeg"
            img.save(jpeg_path, "JPEG")
            logger.info(f"Zmieniono format na JPEG: {image_path} -> {jpeg_path}")
            return jpeg_path
    except Exception as e:
        logger.error(f"Błąd konwersji obrazu {image_path}: {e}")
        return None

def build_process_command(model_type, data_type, local_file, output_dir, num_frames_target):
    if model_type == "room":
        if data_type == "video":
            return f"ns-process-data video --data {local_file} --output-dir {output_dir} --num-frames-target {num_frames_target}"
        else:  # data_type == "images"
            return f"ns-process-data images --data {local_file} --output-dir {output_dir}"
    else:  # model_type == "object"
        if data_type == "video":
            return f"ns-process-data video --data {local_file} --output-dir {output_dir} --num-frames-target {num_frames_target}"
        else:  # data_type == "images" 
            return f"ns-process-data images --data {local_file} --output-dir {output_dir}"
        
def process_data(model_id, model_type, data_type, local_file, local_dir, output_dir, num_frames_target):
    matched_percentage = []
    matched_percentage_found = False
    colmap_counter = 0
    global connection
    
    if data_type == "images" and local_file.endswith(".zip"):
        extract_dir = extract_and_rename_images(local_file, local_dir)
        if not extract_dir:
            logger.error("Nie udało się przetworzyć pliku ZIP, anulowanie procesu.")
            report_error(model_id, "extract_and_rename_images", 1, model_type)
            return False
        local_file = extract_dir
    
    if model_type == "object" and data_type == "video":
        logger.info(f"Przetwarzanie obiektu z wideo: {local_file}")

        connection.process_data_events()
        
        extract_command = f"ns-process-data video --data {local_file} --output-dir {output_dir} --num-frames-target {num_frames_target} --skip-colmap"
        logger.info(f"Uruchamiam ekstrakcję klatek z wideo: {extract_command}")
        
        exit_code_extract = run_command(extract_command)
        if exit_code_extract != 0:
            logger.error(f"Ekstrakcja klatek zakończyła się błędem, kod: {exit_code_extract}")
            report_error(model_id, "ns-process-data frame extraction", exit_code_extract, model_type)
            return False
        connection.process_data_events()
        
        images_path = os.path.join(output_dir, "images")
        logger.info(f"Usuwanie tła z wyekstrahowanych klatek w: {images_path}")
        remove_background_from_images(images_path)
        connection.process_data_events()
        
        local_file = images_path
        data_type = "images"
        
        logger.info(f"Przygotowane obrazy bez tła w: {local_file}")

    elif model_type == "object" and data_type == "images":
        logger.info(f"Usuwanie tła z obrazów dla obiektu: {local_file}")
        remove_background_from_images(local_file)
        connection.process_data_events()
    
    process_command = build_process_command(model_type, data_type, local_file, output_dir, num_frames_target)
    
    connection.process_data_events()

    while colmap_counter < 3:
        connection.process_data_events()
        matched_percentage_found = False
        logger.info(f"Uruchamiam ns-process-data, próba {colmap_counter + 1}: {process_command}")
        exit_code_colmap = run_command(process_command)
        if exit_code_colmap != 0:
            logger.error(f"ns-process-data zakończyło się błędem, kod: {exit_code_colmap}")
            report_error(model_id, "ns-process-data", exit_code_colmap, model_type)
            return False
        connection.process_data_events()
        
        colmap_counter += 1
        
        with open("/app/colmap.log", "r", encoding="utf-8") as log_file:
            for line in log_file:
                match = re.search(r'(\d+\.\d+)%', line)
                if match:
                    matched_percentage.append(float(match.group(1)))
                    matched_percentage_found = True
                    break
        
        os.remove("/app/colmap.log")
        
        if matched_percentage_found and max(matched_percentage) >= 50:
            break
        elif not matched_percentage_found:
            break


    if matched_percentage_found and max(matched_percentage) < 50:
        logger.error(f"ns-process-data zakończyło się błędem, dopasowanie wyniosło {max(matched_percentage)}%")
        report_error(model_id, "ns-process-data", 1, model_type, {"matched_percentage": max(matched_percentage)})
        return False
    
    connection.process_data_events()
    
    return True

def report_error(model_id, step, error_code, model_type, additional_data=None):
    api_key = os.environ.get("API_KEY")
    error_json = {
        "step": step,
        "error_code": error_code
    }
    if additional_data:
        error_json.update(additional_data)
    error = json.dumps(error_json)
    if model_type == "room":
        throw_error_room(model_id, api_key, error)
    else:
        throw_error_object(model_id, api_key, error)
    cleanup()
    return False

def callback(ch, method, properties, body):
    global connection
    try:
        message = json.loads(body)

        container_name = message.get("userId")
        model_id = message.get("id")
        blob_path = message.get("blob_path")
        data_type = message.get("data_type")
        model_type = message.get("model_type")
        num_frames_target = message.get("num_frames_target", 300)
        max_num_iterations = message.get("max_num_iterations", 15000)
        api_key = os.environ.get("API_KEY")

        connection.process_data_events()

        if not container_name or not blob_path:
            logger.error("Brak wymaganych pól w wiadomości.")
            report_error(model_id, "bad_message", 1, model_type)
            connection.process_data_events()
            ch.basic_ack(delivery_tag=method.delivery_tag)
            return

        logger.info(f"Otrzymano żądanie przetwarzania danych: {blob_path}")

        local_file = download_blob(container_name, blob_path)
        if not local_file:
            report_error(model_id,"download_blob", 1, model_type)
            connection.process_data_events()
            ch.basic_ack(delivery_tag=method.delivery_tag)
            return
        
        connection.process_data_events()            

        local_dir = os.path.dirname(local_file)
        output_dir = os.path.join(local_dir, "colmap_output")

        if not process_data(model_id, model_type, data_type, local_file, local_dir, output_dir, num_frames_target):
            connection.process_data_events()
            ch.basic_ack(delivery_tag=method.delivery_tag)
            return
        
        connection.process_data_events()

        logger.info("ns-process-data zakończone sukcesem.")

        if model_type == "room":
            blob_path_thumbnail = f"rooms/{model_id}/{model_id}.jpeg"
            generated_model_thumbnail_path = f"/app/rooms/{model_id}/colmap_output/images/frame_00001.png"
        else:  # model_type == "object"
            blob_path_thumbnail = f"objects/{model_id}/{model_id}.jpeg"
            generated_model_thumbnail_path = f"/app/objects/{model_id}/colmap_output/images/frame_00001.png"

        connection.process_data_events()
        
        generated_model_thumbnail_path = convert_to_jpeg(generated_model_thumbnail_path)
        upload_to_blob(container_name, generated_model_thumbnail_path, blob_path_thumbnail)

        connection.process_data_events()

        train_command = f"ns-train splatfacto --data {output_dir} --max-num-iterations {max_num_iterations} --viewer.quit-on-train-completion True"
        logger.info(f"Uruchamiam ns-train: {train_command}")
        
        exit_code_train = run_command(train_command)
        if exit_code_train != 0:
            report_error(model_id, "ns-train", exit_code_train, model_type)
            connection.process_data_events()
            ch.basic_ack(delivery_tag=method.delivery_tag)
            return
        connection.process_data_events()

        logger.info("ns-train zakończone sukcesem.")

        model_path = find_latest_model_directory("/app/outputs/colmap_output/splatfacto")
        if model_path:
            logger.info(f"Najbardziej aktualny model: {model_path}")

        export_command = f"ns-export gaussian-splat --load-config {model_path}/config.yml --output-dir /app/generated_models --output-filename {model_id}.ply"
        logger.info(f"Uruchamiam ns-export: {export_command}")
        
        exit_code_export = run_command(export_command)
        if exit_code_export != 0:
            report_error(model_id, "ns-export", exit_code_export, model_type)
            connection.process_data_events()
            ch.basic_ack(delivery_tag=method.delivery_tag)
            return
        
        connection.process_data_events()
        
        logger.info("ns-export zakończone sukcesem.")
        
        generated_model_path = f"/app/generated_models/{model_id}"
        logger.info("Konwertuję model do formatu SPLAT...")
        
        convert_command = f"python convert.py {generated_model_path}.ply --output {generated_model_path}.splat"
        exit_code_convert = run_command(convert_command)
        if exit_code_convert != 0:
            report_error(model_id, "convert", exit_code_convert, model_type)
            ch.basic_ack(delivery_tag=method.delivery_tag)
            return
        
        connection.process_data_events()
        
        generated_model_path = f"/app/generated_models/{model_id}.splat"

        if model_type == "room":
            blob_path = f"rooms/{model_id}/{model_id}.splat"
            upload_to_blob(container_name, generated_model_path, blob_path)
            update_room_status(model_id, api_key, True)
            connection.process_data_events()
        else:  # model_type == "object"
            blob_path = f"objects/{model_id}/{model_id}.splat"
            upload_to_blob(container_name, generated_model_path, blob_path)
            update_object_status(model_id, api_key, True)
            connection.process_data_events()
        cleanup()
        ch.basic_ack(delivery_tag=method.delivery_tag)
    except json.JSONDecodeError:
        logger.error("Nie udało się sparsować wiadomości JSON.")
        connection.process_data_events()
        ch.basic_ack(delivery_tag=method.delivery_tag)
    except Exception as e:
        logger.error(f"Wystąpił błąd: {e}")
        connection.process_data_events()
        ch.basic_ack(delivery_tag=method.delivery_tag)
    finally:
        connection.process_data_events()

def start_listener():
    global connection
    while True:
        try:
            logger.info("Starting listener...")
            connection = connect_to_rabbitmq()
            channel = connection.channel()

            channel.basic_qos(prefetch_count=1)

            logger.info("Declaring queue...")
            channel.queue_declare(queue='nerfstudio_commands', durable=True, exclusive=False, auto_delete=False, arguments=None)

            logger.info("Waiting for messages...")
            channel.basic_consume(queue='nerfstudio_commands', on_message_callback=callback, auto_ack=True)
            channel.start_consuming()
        except pika.exceptions.AMQPConnectionError as e:
            logger.error(f"Błąd połączenia z RabbitMQ: {e}")
            time.sleep(5)
        except Exception as e:
            logger.error(f"Błąd w listener.py: {e}")
            time.sleep(5)
            

if __name__ == "__main__":
    try:
        start_listener()
    except KeyboardInterrupt:
        logger.info("Zatrzymano listener.")
        cleanup()
    except Exception as e:
        logger.error(f"Błąd krytyczny: {e}")
        cleanup()