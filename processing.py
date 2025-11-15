import os
import base64
import json

import requests
import zipfile
import ast
import io
import time
import random
from dotenv import load_dotenv
from PIL import Image, ImageOps
from pypdf import PdfWriter, PdfReader
from typing import Optional, Dict, Any, List, Generator, Tuple
from natsort import natsorted
from concurrent.futures import ThreadPoolExecutor, as_completed
from threading import Lock

from paddleocr import DocImgOrientationClassification
import numpy as np

import config

class OpenRouterAPI:
    BASE_URL = config.OPENROUTER_BASE_URL

    def __init__(self, api_key: str):
        if not api_key:
            raise ValueError("API ключ не может быть пустым.")
        self.api_key = api_key
        self.headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json"
        }
        self.session = requests.Session()

    @staticmethod
    def _encode_image_to_base64(image_path: str) -> str:
        with open(image_path, "rb") as image_file:
            return base64.b64encode(image_file.read()).decode('utf-8')

    def _make_request(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """
        Улучшенный метод для выполнения запросов с экспоненциальной задержкой и джиттером.
        Это делает систему более устойчивой к временным сбоям сети и ошибкам сервера.
        """
        max_retries = config.API_MAX_RETRIES
        initial_backoff = config.API_INITIAL_BACKOFF
        max_backoff = config.API_MAX_BACKOFF

        attempt = 0
        while attempt < max_retries:
            try:
                response = self.session.post(self.BASE_URL, headers=self.headers, json=payload,
                                             timeout=config.API_TIMEOUT)
                if response.status_code >= 500 or response.status_code == 429:
                    print(
                        f"Попытка {attempt + 1}/{max_retries}: Получен статус {response.status_code}. Повтор запроса...")
                    response.raise_for_status()

                elif 400 <= response.status_code < 500:
                    print(f"Критическая ошибка клиента (статус {response.status_code}): {response.text}")
                    response.raise_for_status()

                return response.json()

            except requests.exceptions.RequestException as e:
                print(f"Попытка {attempt + 1}/{max_retries}: Ошибка сети/запроса: {e}")
                if attempt == max_retries - 1:
                    print("Превышено количество попыток. Запрос не удался.")
                    raise  # Передаем исключение выше после всех попыток

                backoff = min(initial_backoff * (2 ** attempt), max_backoff)
                jitter = backoff * random.uniform(0.1, 0.5)
                sleep_time = backoff + jitter

                print(f"   Следующая попытка через {sleep_time:.2f} сек...")
                time.sleep(sleep_time)
                attempt += 1

        raise requests.exceptions.RequestException(f"Не удалось выполнить запрос после {max_retries} попыток.")

    def recognize_image(self, image_path: str) -> Tuple[Optional[Dict[str, Any]], Dict[str, int]]:
        """
        Распознает изображение и возвращает распарсенный JSON как словарь и информацию о токенах.
        """
        try:
            base64_image = self._encode_image_to_base64(image_path)
        except IOError as e:
            print(f"Ошибка чтения файла изображения {os.path.basename(image_path)}: {e}")
            return None, {}

        data_url = f"data:image/jpeg;base64,{base64_image}"
        messages = [{"role": "user", "content": [{"type": "text", "text": config.IMAGE_PROMPT},
                                                 {"type": "image_url", "image_url": {"url": data_url}}]}]
        payload = {"model": config.IMAGE_RECOGNITION_MODEL, "messages": messages}

        MAX_PARSE_RETRIES = 3
        RETRY_DELAY_SECONDS = 2

        for attempt in range(MAX_PARSE_RETRIES):
            try:
                result = self._make_request(payload)
                response_content = result['choices'][0]['message']['content'].strip()
                usage_info = result.get('usage', {})

                try:
                    response_content = response_content.replace('```', "").replace('json', "").strip()
                    print(image_path, response_content)
                    return json.loads(response_content), usage_info
                except json.JSONDecodeError:
                    print(
                        f"Попытка {attempt + 1}/{MAX_PARSE_RETRIES}: Ошибка парсинга JSON для {os.path.basename(image_path)}.")
                    print(f"   Ответ модели: {response_content[:200]}...")
                    if attempt < MAX_PARSE_RETRIES - 1:
                        print(f"   Повторная попытка через {RETRY_DELAY_SECONDS} сек...")
                        time.sleep(RETRY_DELAY_SECONDS)
                    else:
                        print(f"   Превышено количество попыток парсинга для файла {os.path.basename(image_path)}.")
                        return None, {}

            except (requests.RequestException, KeyError, IndexError) as e:
                print(f"Критическая ошибка при вызове API для изображения {os.path.basename(image_path)}: {e}")
                return None, {}

        return None, {}

    def recover_document_order(self, text_to_recover: str) -> Tuple[Optional[List[str]], Dict[str, int]]:
        """
        Восстанавливает порядок документа и возвращает информацию о токенах.
        """
        messages = [{"role": "user", "content": config.RECOVERY_PROMPT + "\n\n" + text_to_recover}]
        payload = {"model": config.DOCUMENT_RECOVERY_MODEL, "messages": messages}

        MAX_PARSE_RETRIES = 3
        RETRY_DELAY_SECONDS = 2

        for attempt in range(MAX_PARSE_RETRIES):
            try:
                result = self._make_request(payload)
                content = result['choices'][0]['message']['content']
                usage_info = result.get('usage', {})
                print(result)

                try:
                    array_str_start = content.find('[')
                    array_str_end = content.rfind(']') + 1
                    if array_str_start != -1 and array_str_end != 0:
                        array_str = content[array_str_start:array_str_end]
                        return ast.literal_eval(array_str), usage_info
                    else:
                        raise ValueError("Не найден список в ответе модели.")
                except (ValueError, SyntaxError) as e:
                    print(f"Попытка {attempt + 1}/{MAX_PARSE_RETRIES}: Ошибка парсинга списка из ответа: {e}")
                    print(f"   Ответ модели: {content[:200]}...")
                    if attempt < MAX_PARSE_RETRIES - 1:
                        time.sleep(RETRY_DELAY_SECONDS)
                    else:
                        print("   Превышено количество попыток парсинга списка.")
                        return None, {}

            except (requests.RequestException, json.JSONDecodeError, KeyError, IndexError) as e:
                print(f"Критическая ошибка при вызове API для восстановления порядка: {e}")
                return None, {}

        return None, {}


def stream_analysis_of_zip(zip_archive_path: str, session_dir: str) -> Generator[str, None, None]:
    """
    Фаза 1 в виде генератора: Анализирует архив, отдавая обновления (логи и прогресс).
    """

    def format_event(event_type: str, data: Any) -> str:
        json_data = json.dumps({"type": event_type, "data": data})
        return f"data: {json_data}\n\n"

    def calculate_cost(model_name: str, input_tokens: int, output_tokens: int) -> float:
        """Вспомогательная функция для расчета стоимости на основе данных из конфига."""
        pricing = config.MODEL_PRICING.get(model_name)
        if not pricing:
            return 0.0
        input_cost = (input_tokens / 1_000_000) * pricing.get("input_cost_per_million", 0)
        output_cost = (output_tokens / 1_000_000) * pricing.get("output_cost_per_million", 0)
        return input_cost + output_cost

    try:
        load_dotenv()
        api_key = os.getenv("OPENROUTER_API_KEY")
        if not api_key:
            yield format_event("error", "Ключ OPENROUTER_API_KEY не найден.")
            return

        client = OpenRouterAPI(api_key=api_key)

        yield format_event("log", "Инициализация модели определения ориентации...")
        try:
            orientation_model = DocImgOrientationClassification(model_name="PP-LCNet_x1_0_doc_ori")
            yield format_event("log", "Модель ориентации успешно инициализирована.")
        except Exception as e:
            yield format_event("error", f"Критическая ошибка: не удалось инициализировать модель PaddleOCR: {e}")
            return

        total_cost = 0.0
        ocr_model = config.IMAGE_RECOGNITION_MODEL
        recovery_model = config.DOCUMENT_RECOVERY_MODEL
        token_usage = {
            ocr_model: {'input': 0, 'output': 0},
            recovery_model: {'input': 0, 'output': 0}
        }

        yield format_event("log", "Распаковка архива...")
        is_utf8_archive = False
        z = None
        try:
            try:
                z = zipfile.ZipFile(zip_archive_path, 'r', metadata_encoding='utf-8')
                is_utf8_archive = True
            except:
                if z:
                    try:
                        z.close()
                    except:
                        pass
                z = zipfile.ZipFile(zip_archive_path, 'r')
                is_utf8_archive = False

            extracted_count = 0
            for member in z.infolist():
                if member.filename.startswith('__MACOSX/') or member.filename.startswith(
                        '.') or member.filename.endswith('/'):
                    continue

                original_filename = member.filename
                fixed_filename = original_filename

                if not is_utf8_archive:
                    encoding_methods = [
                        ('cp437', 'utf-8'),
                        ('cp866', 'utf-8'),
                        ('windows-1251', 'utf-8'),
                        ('latin1', 'utf-8'),
                        ('iso-8859-1', 'utf-8'),
                    ]

                    try:
                        original_filename.encode('utf-8')
                        fixed_filename = original_filename
                    except UnicodeEncodeError:
                        for from_enc, to_enc in encoding_methods:
                            try:
                                fixed_filename = original_filename.encode(from_enc).decode(to_enc, errors='ignore')
                                if fixed_filename != original_filename and len(fixed_filename.strip()) > 0:
                                    break
                            except (UnicodeEncodeError, UnicodeDecodeError, LookupError):
                                continue
                        else:
                            fixed_filename = original_filename

                try:
                    temp_member = member
                    temp_member.filename = fixed_filename
                    z.extract(temp_member, session_dir)
                    extracted_count += 1
                except Exception as extract_error:
                    try:
                        z.extract(member, session_dir)
                        extracted_count += 1
                    except Exception as fallback_error:
                        continue

            yield format_event("log", f"Архив распакован, извлечено {extracted_count} файлов")

        except zipfile.BadZipFile:
            yield format_event("error", "Некорректный ZIP-архив.")
            return
        except Exception as e:
            yield format_event("log", f"Ошибка при извлечении архива: {e}")
            yield format_event("log", "Пробуем альтернативный метод извлечения...")
            try:
                with zipfile.ZipFile(zip_archive_path, 'r') as z:
                    z.extractall(session_dir)
                    yield format_event("log", "Архив извлечен стандартным методом")

                    for root, dirs, files in os.walk(session_dir):
                        dirs[:] = [d for d in dirs if d != '__MACOSX']
                        for file in files[:]:
                            if file.startswith('.') or file == 'desktop.ini':
                                file_path = os.path.join(root, file)
                                try:
                                    os.remove(file_path)
                                    yield format_event("log", f"Удален системный файл: {file}")
                                except:
                                    pass

                    macosx_path = os.path.join(session_dir, '__MACOSX')
                    if os.path.exists(macosx_path):
                        try:
                            import shutil
                            shutil.rmtree(macosx_path)
                            yield format_event("log", "Удалена папка __MACOSX")
                        except:
                            pass

            except zipfile.BadZipFile:
                yield format_event("error", "Некорректный ZIP-архив.")
                return
            except Exception as fallback_error:
                yield format_event("error", f"Критическая ошибка извлечения архива: {fallback_error}")
                return
        finally:
            if z:
                try:
                    z.close()
                except:
                    pass

        yield format_event("log", "Поиск изображений...")
        try:
            all_files_with_paths = []

            for root, dirs, files in os.walk(session_dir):
                for file in files:
                    full_path = os.path.join(root, file)
                    relative_path = os.path.relpath(full_path, session_dir)

                    if os.path.isfile(full_path):
                        all_files_with_paths.append((file, full_path, relative_path))

        except Exception as e:
            yield format_event("log", f"Ошибка поиска файлов: {e}")
            return

        valid_images = []
        valid_image_paths = []

        for filename, full_path, relative_path in all_files_with_paths:
            if (filename.startswith('.') or '__MACOSX' in relative_path or
                    not filename.lower().endswith(config.IMAGE_EXTENSIONS) or
                    not os.path.exists(full_path)):
                continue

            try:
                file_size = os.path.getsize(full_path)

                with open(full_path, 'rb') as f:
                    first_bytes = f.read(20)

                img_opened = False

                try:
                    with Image.open(full_path) as img:
                        img.load()
                        img_opened = True
                except:
                    pass

                if not img_opened:
                    try:
                        if first_bytes.startswith(b'\xff\xd8\xff'):
                            with Image.open(full_path) as img:
                                img.format = 'JPEG'
                                img_opened = True
                        elif first_bytes.startswith(b'\x89PNG\r\n\x1a\n'):
                            with Image.open(full_path) as img:
                                img.format = 'PNG'
                                img_opened = True
                    except:
                        pass

                if not img_opened and file_size > 100:
                    temp_path = full_path + ".temp"
                    try:
                        with open(full_path, 'rb') as src, open(temp_path, 'wb') as dst:
                            data = src.read()
                            dst.write(data)

                        with Image.open(temp_path) as img:
                            img.load()
                            img_opened = True
                    except Exception:
                        pass
                    finally:
                        if os.path.exists(temp_path):
                            os.remove(temp_path)

                valid_images.append(filename)
                valid_image_paths.append(full_path)


            except Exception as e:
                yield format_event("log", f"Ошибка валидации файла {filename}: {e}. Файл будет пропущен.")
                continue

        all_files = natsorted(valid_images)
        total_files = len(all_files)
        yield format_event("log", f"Найдено {total_files} валидных изображений для обработки: {all_files}")

        if total_files == 0:
            yield format_event("error", "Не найдено валидных изображений для обработки.")
            return

        yield format_event("progress", {"current": 0, "total": total_files, "message": "Файлы найдены"})

        pages_data = {}
        recognized_texts_for_reorder = {}
        progress_lock = Lock()
        processed_count = 0
        filename_to_path = {filename: path for filename, path in zip(valid_images, valid_image_paths)}
        max_workers = config.PROCESSING_THREADS
        yield format_event("log", f"Начинаем параллельную обработку с {max_workers} потоками")

        model_lock = Lock()

        def process_image(filename_with_index):
            """
            Изолированная функция для обработки одного изображения.
            """
            i, filename = filename_with_index
            target_path = os.path.join(session_dir, filename)
            log_messages = []

            source_path = filename_to_path[filename]
            if source_path != target_path:
                try:
                    import shutil
                    shutil.copy2(source_path, target_path)
                except IOError as e:
                    raise RuntimeError(f"Не удалось скопировать файл {filename} в рабочую директорию: {e}")

            with Image.open(target_path) as img:
                img = ImageOps.exif_transpose(img)
                rotation = 0
                try:
                    img_np = np.ascontiguousarray(img.convert('RGB'))

                    with model_lock:
                        output = orientation_model.predict(img_np, batch_size=1)

                    result = output[0]
                    orientation_label = result['label_names'][0]
                    confidence_score = result['scores'][0]
                    log_messages.append(
                        f"Анализ '{filename}': ориентация {orientation_label}° (уверенность: {confidence_score:.2f})")
                    rotation = int(orientation_label)

                except Exception as e:
                    log_messages.append(f"Ошибка PaddleOCR для '{filename}': {e}. Файл не будет повернут.")
                    rotation = 0

                if rotation != 0:
                    log_messages.append(f"Поворачиваем '{filename}' на {rotation} градусов...")
                    final_img = img.rotate(rotation, expand=True)
                else:
                    final_img = img

                final_img_gray = ImageOps.grayscale(final_img)
                final_img_gray = ImageOps.autocontrast(final_img_gray, cutoff=1)
                final_img_gray.save(target_path)

            recognition_result, usage_info = client.recognize_image(target_path)
            if recognition_result is None:
                raise RuntimeError(f"Не удалось получить результат распознавания для {filename}.")
            return i, filename, recognition_result, usage_info, log_messages

        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            tasks = [(i, filename) for i, filename in enumerate(all_files)]
            future_to_task = {executor.submit(process_image, task): task for task in tasks}

            for future in as_completed(future_to_task):
                task_info = future_to_task[future]
                i_original, filename = task_info

                try:
                    i, filename_result, recognition_result, usage_info, log_messages = future.result()

                    with progress_lock:
                        for msg in log_messages:
                            yield format_event("log", msg)

                        if usage_info:
                            input_tokens = usage_info.get("prompt_tokens", 0)
                            output_tokens = usage_info.get("completion_tokens", 0)

                            cost_for_file = calculate_cost(ocr_model, input_tokens, output_tokens)
                            total_cost += cost_for_file

                            token_usage[ocr_model]['input'] += input_tokens
                            token_usage[ocr_model]['output'] += output_tokens

                            log_msg = (f"Обработан файл: '{filename_result}': "
                                       f"Inp={input_tokens}/Out={output_tokens}"
                                       f" Price:${cost_for_file:.6f}")
                            yield format_event("log", log_msg)

                        processed_count += 1
                        progress_message = f"Обработано {filename_result} ({processed_count}/{total_files})"
                        yield format_event("progress", {"current": processed_count, "total": total_files,
                                                        "message": progress_message})

                        if recognition_result and isinstance(recognition_result, dict):
                            pages_data[filename_result] = {"filename": filename_result, **recognition_result}
                            recognized_text = recognition_result.get("text", "")
                            if recognized_text.strip():
                                recognized_texts_for_reorder[filename_result] = recognized_text

                except Exception as e:
                    with progress_lock:
                        processed_count += 1
                        error_message = f"Ошибка при обработке файла {filename}: {e}"
                        yield format_event("log", error_message)
                        yield format_event("progress", {"current": processed_count, "total": total_files,
                                                        "message": f"Ошибка: {filename}"})

        if not recognized_texts_for_reorder:
            yield format_event("error", "Не удалось распознать текст ни на одном изображении.")
            return

        yield format_event("log", "Сортировка обработанных файлов...")
        processed_files_sorted = natsorted(list(pages_data.keys()))

        yield format_event("log", "Определение порядка страниц...")
        text_to_reconstruct = "".join(
            f"filename:{f} \ndoc_type:{pages_data[f].get('doc_type', 'не указан')} \ntext:{recognized_texts_for_reorder[f]} \n--END-OF-PAGE-- \n\n"
            for f in processed_files_sorted if f in recognized_texts_for_reorder)

        order_result, recovery_usage = client.recover_document_order(text_to_reconstruct)

        if recovery_usage:
            input_tokens = recovery_usage.get("prompt_tokens", 0)
            output_tokens = recovery_usage.get("completion_tokens", 0)
            cost_for_recovery = calculate_cost(recovery_model, input_tokens, output_tokens)
            total_cost += cost_for_recovery
            token_usage[recovery_model]['input'] += input_tokens
            token_usage[recovery_model]['output'] += output_tokens
            log_msg = (f"Восстановление порядка: "
                       f"входящие {input_tokens} / исходящие {output_tokens} токенов. "
                       f"Стоимость: ${cost_for_recovery:.6f}")
            yield format_event("log", log_msg)

        yield format_event("log", "--- ОБЩИЙ ИТОГ ---")
        yield format_event("log",
                           f"Распознавание ({ocr_model}): Входящие {token_usage[ocr_model]['input']} / Исходящие {token_usage[ocr_model]['output']} токенов.")
        yield format_event("log",
                           f"Восстановление ({recovery_model}): Входящие {token_usage[recovery_model]['input']} / Исходящие {token_usage[recovery_model]['output']} токенов.")
        yield format_event("log", f"ОБЩАЯ СТОИМОСТЬ ОБРАБОТКИ: ${total_cost:.6f}")
        time.sleep(3)

        suggested_order = []
        if isinstance(order_result, list):
            suggested_order = [fname for fname in order_result if fname in pages_data]

        for fname in processed_files_sorted:
            if fname not in suggested_order:
                suggested_order.append(fname)

        final_payload = {"pages": pages_data, "suggested_order": suggested_order}
        yield format_event("done", final_payload)

    except Exception as e:
        import traceback
        error_details = traceback.format_exc()
        yield format_event("error", f"Произошла непредвиденная критическая ошибка: {e}\n{error_details}")


def assemble_documents(session_dir: str, final_order: List[Dict[str, Any]]) -> Dict[str, str]:
    """
    Собирает итоговые документы (PDF и TXT) из обработанных файлов.
    """
    output_pdf_path = os.path.join(session_dir, 'combined_document.pdf')
    output_txt_path = os.path.join(session_dir, 'combined_text.txt')
    pdf_writer = PdfWriter()

    for page_data in final_order:
        filename = page_data.get('filename')
        if not filename:
            continue

        path = os.path.join(session_dir, filename)
        if not os.path.exists(path):
            print(f"Предупреждение: Файл {filename} не найден и будет пропущен.")
            continue

        try:
            with Image.open(path) as img:
                if img.mode != 'RGB':
                    img = img.convert('RGB')
                pdf_buffer = io.BytesIO()
                img.save(pdf_buffer, format='PDF', resolution=100.0)
                pdf_buffer.seek(0)
                image_pdf_reader = PdfReader(pdf_buffer)
                if image_pdf_reader.pages:
                    pdf_writer.add_page(image_pdf_reader.pages[0])
                else:
                    print(f"Предупреждение: Не удалось создать PDF страницу для {filename}.")

        except Exception as e:
            print(f"Ошибка при добавлении {filename} в PDF: {e}.")

    final_pdf_path = ""
    if len(pdf_writer.pages) > 0:
        try:
            with open(output_pdf_path, 'wb') as output_file:
                pdf_writer.write(output_file)
            final_pdf_path = output_pdf_path
        except IOError as e:
            print(f"Критическая ошибка при сохранении PDF: {e}")
    else:
        print("Предупреждение: Итоговый PDF не был создан.")

    final_txt_path = ""
    try:
        with open(output_txt_path, 'w', encoding='utf-8') as txt_file:
            for i, page_data in enumerate(final_order):
                text = page_data.get('text', '')
                txt_file.write(text)
                if i < len(final_order) - 1:
                    txt_file.write("\n\n--- Следующая страница ---\n\n")
        final_txt_path = output_txt_path
    except IOError as e:
        print(f"Критическая ошибка при создании TXT файла: {e}")

    return {
        "pdf_path": os.path.basename(final_pdf_path) if final_pdf_path else "",
        "txt_path": os.path.basename(final_txt_path) if final_txt_path else ""
    }
