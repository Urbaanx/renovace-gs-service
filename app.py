from flask import Flask, request, jsonify
import subprocess
import os
import threading
import uuid
import signal

app = Flask(__name__)

script_statuses = {}
active_processes = {}

def run_script(script_path, args, job_id):
    try:
        os.chdir('/root/gs-engine')
        
        full_command = ['conda', 'run', '--no-capture-output', '-n', 'gaussian_splatting', 'python', script_path] + args
        
        process = subprocess.Popen(
            full_command, 
            stdout=subprocess.PIPE, 
            stderr=subprocess.PIPE, 
            text=True,
            bufsize=1,
            universal_newlines=True,
            preexec_fn=os.setsid
        )

        active_processes[job_id] = process
        
        output_lines = []
        
        while True:
            stdout_line = process.stdout.readline()
            stderr_line = process.stderr.readline()

            if stdout_line:
                print(f"STDOUT [{job_id}]: {stdout_line.strip()}")
                output_lines.append(stdout_line)
            if stderr_line:
                print(f"STDERR [{job_id}]: {stderr_line.strip()}")
                output_lines.append(stderr_line)

            if process.poll() is not None and not stdout_line and not stderr_line:
                break

        script_statuses[job_id] = {
            'status': 'completed' if process.returncode == 0 else 'failed',
            'output': '\n'.join(output_lines),
            'error': '' if process.returncode == 0 else '\n'.join(output_lines)
        }

        del active_processes[job_id]

    except Exception as e:
        script_statuses[job_id] = {
            'status': 'error', 
            'error': str(e)
        }

        if job_id in active_processes:
            del active_processes[job_id]


@app.route('/test')
def test():
    return jsonify({"status": "ok"})

@app.route('/run_convert', methods=['POST'])
def run_convert():
    data = request.json
    dataset_path = data.get('args', [])
    
    job_id = str(uuid.uuid4())
    
    script_statuses[job_id] = {'status': 'running'}
    
    threading.Thread(
        target=run_script, 
        kwargs={
          'script_path': '/root/gs-engine/convert.py',
          'args': ['--no_gpu', '-s'] + dataset_path,
          'job_id': job_id
        }
    ).start()
    
    return jsonify({'job_id': job_id})

@app.route('/run_train', methods=['POST'])
def run_train():
    data = request.json
    dataset_path = data.get('args', [])
    
    job_id = str(uuid.uuid4())
    
    script_statuses[job_id] = {'status': 'running'}

    threading.Thread(
        target=run_script, 
        kwargs={
            'script_path': '/root/gs-engine/train.py',
            'args': ['-s'] + dataset_path,
            'job_id': job_id
        }
    ).start()
    
    return jsonify({'job_id': job_id})

@app.route('/job_status/<job_id>', methods=['GET'])
def get_job_status(job_id):
    status = script_statuses.get(job_id, {'status': 'not_found'})
    return jsonify(status)


@app.route('/job_shutdown/<job_id>', methods=['POST'])
def job_shutdown(job_id):
    if job_id in active_processes:
        process = active_processes[job_id]
        try:
            os.killpg(os.getpgid(process.pid), signal.SIGINT)

            script_statuses[job_id] = {
                'status': 'terminated',
                'output': '',
                'error': ''
            }

            return jsonify({'status' : 'Job stopped successfully'})
        except Exception as e:
            return jsonify({'error': str(e)}), 500
    else:
        return jsonify({'error': 'Job not found or already completed'}), 404

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5000)