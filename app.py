import os
import shortuuid
import json
from flask import Flask, render_template, request, jsonify, send_from_directory, Response
from werkzeug.utils import secure_filename
from PIL import Image
from processing import stream_analysis_of_zip, assemble_documents

# Настройка приложения и создание необходимых папок
if not os.path.exists('uploads'):
    os.makedirs('uploads')
if not os.path.exists('results'):
    os.makedirs('results')

app = Flask(__name__)
app.config['TIMEOUT'] = 600
app.config['UPLOADS_DIR'] = os.path.join(os.getcwd(), 'uploads')
app.config['RESULTS_DIR'] = os.path.join(os.getcwd(), 'results')


@app.route('/')
def index():
    """Отображает главную страницу приложения."""
    return render_template('index.html')


@app.route('/upload', methods=['POST'])
def upload_file():
    """
    Шаг 1: Принимает ZIP-архив, создает для него уникальную сессию и сохраняет файл.
    ИСПРАВЛЕНИЕ: Возвращает на клиент и ID сессии, и точное, безопасное имя файла.
    Это делает следующий шаг анализа надежным.
    """
    if 'zip_file' not in request.files:
        return jsonify({"error": "Файл не найден в запросе"}), 400

    file = request.files['zip_file']
    if file.filename == '' or not file.filename.endswith('.zip'):
        return jsonify({"error": "Пожалуйста, выберите корректный .zip архив"}), 400

    # Создание уникальной директории для сессии
    session_id = shortuuid.uuid()
    session_dir = os.path.join(app.config['RESULTS_DIR'], session_id)
    os.makedirs(session_dir)

    # Использование secure_filename для предотвращения атак на путь к файлу
    zip_filename = secure_filename(file.filename)
    zip_path = os.path.join(session_dir, zip_filename)
    file.save(zip_path)

    # Возвращаем оба идентификатора на фронтенд для использования в следующем запросе
    return jsonify({"success": True, "session_id": session_id, "zip_filename": zip_filename})


@app.route('/analyze/<session_id>/<zip_filename>')
def analyze_stream(session_id, zip_filename):
    """
    Шаг 2: Запускает процесс анализа и стримит логи и прогресс клиенту через Server-Sent Events.
    ИСПРАВЛЕНИЕ: Принимает точное имя файла, что полностью исключает ошибку "файл не найден".
    """
    session_dir = os.path.join(app.config['RESULTS_DIR'], session_id)

    # Формируем путь к конкретному, точно известному файлу
    zip_path = os.path.join(session_dir, zip_filename)

    # Проверяем, что этот файл действительно существует перед началом обработки
    if not os.path.exists(zip_path):
        def error_generator():
            # Форматируем ошибку в стандартном для SSE формате, чтобы клиент мог ее обработать
            error_data = json.dumps(
                {"type": "error", "data": "Критическая ошибка: ZIP-файл сессии не найден на сервере."})
            yield f'data: {error_data}\n\n'

        return Response(error_generator(), mimetype='text/event-stream')

    # Запускаем генератор и возвращаем его как SSE поток
    return Response(stream_analysis_of_zip(zip_path, session_dir), mimetype='text/event-stream')


@app.route('/rotate/<session_id>/<filename>', methods=['POST'])
def rotate_image_endpoint(session_id, filename):
    """Обрабатывает запрос на поворот изображения на 90 градусов."""
    session_dir = os.path.join(app.config['RESULTS_DIR'], session_id)
    file_path = os.path.join(session_dir, filename)
    if not os.path.exists(file_path):
        return jsonify({"error": "Файл для поворота не найден"}), 404
    try:
        with Image.open(file_path) as img:
            rotated_img = img.rotate(-90, expand=True)
            rotated_img.save(file_path)
        return jsonify({"success": True})
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route('/assemble', methods=['POST'])
def assemble_final_documents():
    """Собирает финальные PDF и TXT документы на основе данных от пользователя."""
    data = request.json
    session_id = data.get('session_id')
    final_order = data.get('pages')
    if not session_id or not final_order:
        return jsonify({"error": "Недостаточно данных для сборки документов"}), 400

    session_dir = os.path.join(app.config['RESULTS_DIR'], session_id)
    result_paths = assemble_documents(session_dir, final_order)

    return jsonify({
        "success": True,
        "download_links": {
            "pdf": f"/results/{session_id}/{result_paths['pdf_path']}",
            "txt": f"/results/{session_id}/{result_paths['txt_path']}",
        }
    })


@app.route('/results/<session_id>/<filename>')
def serve_result_file(session_id, filename):
    """Отдает статические файлы из папок сессий (изображения, итоговые PDF и TXT)."""
    session_dir = os.path.join(app.config['RESULTS_DIR'], session_id)
    return send_from_directory(session_dir, filename)


if __name__ == '__main__':
    app.run(debug=False, threaded=True, host='0.0.0.0', port=5002)