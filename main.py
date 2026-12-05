from flask import Flask, render_template, request, jsonify
from datetime import datetime
from dotenv import load_dotenv
import json
import redis
import uuid
import os

# Carregar configurações do .env
load_dotenv()

app = Flask(__name__)
app.config['SECRET_KEY'] = os.getenv(
    'SECRET_KEY',
    'chave-secreta-desenvolvimento'
)

# Conexão com Redis
redis_client = redis.Redis(
    host=os.getenv('REDIS_HOST'),
    port=int(os.getenv('REDIS_PORT', 6379)),
    username=os.getenv('REDIS_USERNAME', 'default'),
    password=os.getenv('REDIS_PASSWORD'),
    decode_responses=True,
    socket_connect_timeout=10,
    socket_timeout=10
)

TASKS_KEY = "todo_tasks"


def get_tasks():
    """Buscar tarefas armazenadas no Redis."""
    try:
        tasks_data = redis_client.get(TASKS_KEY)

        if tasks_data:
            return json.loads(tasks_data)

        return []

    except (redis.RedisError, json.JSONDecodeError) as e:
        print(f"Erro ao buscar tarefas: {e}")
        raise RuntimeError(f"Erro ao buscar tarefas no Redis: {e}")


def save_tasks(tasks):
    """Salvar tarefas no Redis."""
    try:
        tasks_json = json.dumps(tasks, ensure_ascii=False)
        redis_client.set(TASKS_KEY, tasks_json)
        return True

    except (redis.RedisError, TypeError) as e:
        print(f"Erro ao salvar tarefas: {e}")
        return False


def get_pending_count():
    """Contar tarefas pendentes."""
    tasks = get_tasks()
    return sum(1 for task in tasks if not task.get('completed', False))


@app.route('/')
def index():
    return render_template('index.html')


@app.route('/api/tasks', methods=['GET'])
def api_get_tasks():
    """Buscar todas as tarefas."""
    try:
        tasks = get_tasks()
        tasks.sort(key=lambda task: task.get('order', 0))

        pending_count = sum(
            1 for task in tasks
            if not task.get('completed', False)
        )

        return jsonify({
            'success': True,
            'tasks': tasks,
            'pending_count': pending_count
        })

    except Exception as e:
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


@app.route('/api/tasks', methods=['POST'])
def api_add_task():
    """Adicionar nova tarefa."""
    try:
        data = request.get_json(silent=True) or {}
        text = data.get('text', '').strip()

        if not text:
            return jsonify({
                'success': False,
                'error': 'Texto da tarefa é obrigatório'
            }), 400

        tasks = get_tasks()

        new_task = {
            'id': str(uuid.uuid4()),
            'text': text,
            'completed': False,
            'order': len(tasks),
            'created_at': datetime.now().isoformat()
        }

        tasks.append(new_task)

        if save_tasks(tasks):
            return jsonify({
                'success': True,
                'task': new_task
            })

        return jsonify({
            'success': False,
            'error': 'Erro ao salvar tarefa no Redis'
        }), 500

    except Exception as e:
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


@app.route('/api/tasks/<task_id>', methods=['DELETE'])
def api_delete_task(task_id):
    """Remover uma tarefa."""
    try:
        tasks = get_tasks()

        updated_tasks = [
            task for task in tasks
            if task['id'] != task_id
        ]

        if len(updated_tasks) == len(tasks):
            return jsonify({
                'success': False,
                'error': 'Tarefa não encontrada'
            }), 404

        # Reorganizar posições após exclusão
        for position, task in enumerate(updated_tasks):
            task['order'] = position

        if save_tasks(updated_tasks):
            return jsonify({
                'success': True,
                'message': 'Tarefa removida com sucesso'
            })

        return jsonify({
            'success': False,
            'error': 'Erro ao remover tarefa no Redis'
        }), 500

    except Exception as e:
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


@app.route('/api/tasks/<task_id>/toggle', methods=['PUT'])
def api_toggle_task(task_id):
    """Marcar ou desmarcar tarefa como concluída."""
    try:
        tasks = get_tasks()
        task_found = False

        for task in tasks:
            if task['id'] == task_id:
                task['completed'] = not task.get('completed', False)
                task_found = True
                break

        if not task_found:
            return jsonify({
                'success': False,
                'error': 'Tarefa não encontrada'
            }), 404

        if save_tasks(tasks):
            return jsonify({
                'success': True,
                'message': 'Status da tarefa atualizado'
            })

        return jsonify({
            'success': False,
            'error': 'Erro ao atualizar tarefa no Redis'
        }), 500

    except Exception as e:
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


@app.route('/api/tasks/reorder', methods=['PUT'])
def api_reorder_tasks():
    """Reordenar tarefas após arrastar e soltar."""
    try:
        data = request.get_json(silent=True) or {}
        task_ids = data.get('task_ids', [])

        print("ORDEM RECEBIDA DO NAVEGADOR:", task_ids)

        if not isinstance(task_ids, list):
            return jsonify({
                'success': False,
                'error': 'Formato de ordem inválido'
            }), 400

        tasks = get_tasks()
        task_map = {
            task['id']: task
            for task in tasks
        }

        # Verificar se todos os IDs são válidos e únicos
        if (
            len(task_ids) != len(tasks)
            or len(set(task_ids)) != len(task_ids)
            or set(task_ids) != set(task_map.keys())
        ):
            return jsonify({
                'success': False,
                'error': 'A lista de tarefas recebida é inválida'
            }), 400

        # Montar a lista na nova ordem
        reordered_tasks = []

        for position, task_id in enumerate(task_ids):
            task = task_map[task_id]
            task['order'] = position
            reordered_tasks.append(task)

        # Salvar no Redis
        if not save_tasks(reordered_tasks):
            return jsonify({
                'success': False,
                'error': 'Não foi possível salvar a nova ordem no Redis'
            }), 500

        print("NOVA ORDEM SALVA NO REDIS!")

        return jsonify({
            'success': True,
            'message': 'Ordem das tarefas atualizada'
        })

    except Exception as e:
        print(f"Erro ao reordenar tarefas: {e}")

        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


if __name__ == '__main__':
    try:
        redis_client.ping()
        print("Redis conectado com sucesso!")
    except redis.RedisError as e:
        print(f"Erro na conexão com Redis: {e}")

    app.run(debug=True, port=5001)