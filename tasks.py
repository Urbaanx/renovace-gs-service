from celery_app import app
from listener import callback_celery

@app.task(bind=True, max_retries=0)
def process_message(self, body):
    callback_celery(body)