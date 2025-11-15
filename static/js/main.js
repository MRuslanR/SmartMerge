document.addEventListener('DOMContentLoaded', () => {
    // --- 1. ГЛОБАЛЬНОЕ СОСТОЯНИЕ ПРИЛОЖЕНИЯ ---
    // Здесь хранится вся информация о текущей сессии обработки.
    let documentState = {
        sessionId: null,
        zipFilename: null,
        pages: {}, // Объект для быстрого доступа к данным страницы по имени файла
        order: [], // Массив имен файлов, который определяет их порядок
        selectedPages: new Set(), // Множество выделенных страниц
    };

    // --- 2. ПОЛУЧЕНИЕ DOM ЭЛЕМЕНТОВ ---
    // Собираем все необходимые элементы в один объект для удобного доступа.
    const UI = {
        sections: {
            upload: document.getElementById('upload-section'),
            processing: document.getElementById('processing-section'),
            editor: document.getElementById('editor-section'),
            results: document.getElementById('results-section'),
        },
        form: document.getElementById('upload-form'),
        fileInput: document.getElementById('zip-file-input'),
        uploadZone: document.getElementById('upload-zone'),
        fileNameDisplay: document.getElementById('file-name'),
        processBtn: document.getElementById('process-btn'),
        assembleBtn: document.getElementById('assemble-btn'),
        backToEditorBtn: document.getElementById('back-to-editor-btn'),
        backToUploadBtn: document.getElementById('back-to-upload-btn'),
        pageGrid: document.getElementById('page-grid'),
        logContainer: document.getElementById('log-container'),
        downloadLinksContainer: document.getElementById('download-links'),
        progressBar: document.getElementById('progress-bar'),
        progressText: document.getElementById('progress-text'),
        resetButton: document.getElementById('reset-button'),
        imageModal: {
            overlay: document.getElementById('image-modal'),
            content: document.getElementById('modal-image-content'),
            closeBtn: document.querySelector('.modal-close'),
            prevBtn: document.getElementById('modal-prev-btn'),
            nextBtn: document.getElementById('modal-next-btn'),
            rotateBtn: document.getElementById('modal-rotate-btn'),
        },
        toastContainer: document.getElementById('toast-notification'),
    };

    // --- 3. РЕГИСТРАЦИЯ ОБРАБОТЧИКОВ СОБЫТИЙ ---

    // Обработка Drag & Drop и выбора файла
    UI.uploadZone.addEventListener('click', () => UI.fileInput.click());
    UI.uploadZone.addEventListener('dragover', e => { e.preventDefault(); UI.uploadZone.classList.add('dragover'); });
    UI.uploadZone.addEventListener('dragleave', () => UI.uploadZone.classList.remove('dragover'));
    UI.uploadZone.addEventListener('drop', handleFileDrop);
    UI.fileInput.addEventListener('change', () => updateFileNameDisplay(UI.fileInput.files));

    // Основной процесс
    UI.form.addEventListener('submit', handleFormSubmit);
    UI.assembleBtn.addEventListener('click', handleAssembleRequest);

    // Навигация и управление UI
    UI.backToEditorBtn.addEventListener('click', () => showSection('editor'));
    UI.backToUploadBtn.addEventListener('click', () => showSection('upload'));
    UI.imageModal.closeBtn.addEventListener('click', closeImageModal);
    UI.imageModal.prevBtn.addEventListener('click', showPrevImage);
    UI.imageModal.nextBtn.addEventListener('click', showNextImage);
    UI.imageModal.rotateBtn.addEventListener('click', rotateModalImage);
    UI.imageModal.overlay.addEventListener('click', (e) => { if (e.target === UI.imageModal.overlay) closeImageModal(); });
    document.addEventListener('keydown', handleGlobalKeydown);

    // --- 4. ОСНОВНАЯ ЛОГИКА ---

    /**
     * Обрабатывает отправку формы: загружает файл и запускает анализ.
     */
    async function handleFormSubmit(e) {
        e.preventDefault();
        if (UI.fileInput.files.length === 0) {
            showToast('Пожалуйста, выберите файл для загрузки.');
            return;
        }

        setButtonProcessingState(UI.processBtn, true);
        resetUIForProcessing();
        showSection('processing');

        const formData = new FormData();
        formData.append('zip_file', UI.fileInput.files[0]);

        try {
            // Шаг 1: Загрузка файла. Получаем session_id и zip_filename.
            const uploadResponse = await fetch('/upload', { method: 'POST', body: formData });
            const uploadData = await uploadResponse.json();
            if (!uploadResponse.ok) throw new Error(uploadData.error || 'Ошибка загрузки файла на сервер.');

            documentState.sessionId = uploadData.session_id;
            documentState.zipFilename = uploadData.zip_filename;

            // Шаг 2: Запуск стриминга анализа.
            startAnalysisStream();

        } catch (error) {
            showToast(`Критическая ошибка: ${error.message}`);
            showSection('upload');
            setButtonProcessingState(UI.processBtn, false);
        }
    }

    /**
     * Запускает SSE-поток для получения логов и прогресса анализа.
     */
    function startAnalysisStream() {
        const { sessionId, zipFilename } = documentState;
        const eventSource = new EventSource(`/analyze/${sessionId}/${zipFilename}`);

        eventSource.onmessage = (event) => {
            const parsedEvent = JSON.parse(event.data);
            const { type, data } = parsedEvent;

            switch (type) {
                case 'log': logMessage(data); break;
                case 'progress': updateProgress(data); break;
                case 'error':
                    logMessage(`❌ ОШИБКА: ${data}`);
                    showToast(`Ошибка анализа: ${data}`);
                    eventSource.close();
                    // НЕ переключаемся на upload, оставляем окно логов открытым
                    // showSection('upload');
                    setButtonProcessingState(UI.processBtn, false);
                    UI.backToUploadBtn.style.display = 'inline-block';
                    break;
                case 'done':
                    logMessage('✅ Анализ завершен. Загрузка редактора...');
                    initializeEditor(data);
                    eventSource.close();
                    break;
            }
        };

        eventSource.onerror = () => {
            logMessage('❌ Ошибка соединения с сервером. Поток анализа прерван.');
            showToast('Ошибка соединения с сервером. Поток анализа прерван.');
            eventSource.close();
            // НЕ переключаемся на upload, оставляем окно логов открытым
            // showSection('upload');
            setButtonProcessingState(UI.processBtn, false);
            UI.backToUploadBtn.style.display = 'inline-block';
        };
    }

    /**
     * Инициализирует редактор на основе данных, полученных с сервера.
     */
    function initializeEditor(payload) {
        // Добавляем URL для доступа к изображениям на фронтенде
        Object.values(payload.pages).forEach(page => {
            page.url = `/results/${documentState.sessionId}/${page.filename}`;
        });
        documentState.pages = payload.pages;
        documentState.order = payload.suggested_order;
        documentState.selectedPages.clear(); // Очищаем выделение при загрузке нового документа

        renderPageGrid();

        const pageGridWrapper = document.getElementById('page-grid-wrapper');

        const sortable = new Sortable(UI.pageGrid, {
            animation: 150,
            ghostClass: 'sortable-ghost',
            dragClass: 'sortable-drag',
            scroll: pageGridWrapper,
            scrollSensitivity: 60,
            scrollSpeed: 20,
            bubbleScroll: true,
            onStart: (evt) => {
                // Если начинаем перетаскивание выделенного элемента,
                // то включаем режим множественного перетаскивания
                const draggedFilename = evt.item.dataset.filename;
                if (documentState.selectedPages.has(draggedFilename) && documentState.selectedPages.size > 1) {
                    sortable.multiDragMode = true;
                    // Скрываем невыделенные элементы для лучшей визуализации
                    document.querySelectorAll('.page-card:not(.selected)').forEach(card => {
                        card.style.opacity = '0.3';
                    });
                } else {
                    sortable.multiDragMode = false;
                }
            },
            onEnd: (evt) => {
                // Восстанавливаем видимость всех элементов
                document.querySelectorAll('.page-card').forEach(card => {
                    card.style.opacity = '';
                });
                
                const draggedFilename = evt.item.dataset.filename;
                
                if (sortable.multiDragMode && documentState.selectedPages.has(draggedFilename) && documentState.selectedPages.size > 1) {
                    // Обработка перемещения нескольких выделенных элементов
                    const selectedItems = Array.from(documentState.selectedPages); // Сохраняем порядок выделения
                    
                    // Определяем направление перетаскивания
                    const draggedIndex = documentState.order.indexOf(draggedFilename);
                    const isMovingRight = evt.newIndex > draggedIndex;
                    
                    // Создаем новый массив без выделенных элементов
                    const remainingItems = documentState.order.filter(filename => !documentState.selectedPages.has(filename));
                    
                    // Определяем целевую позицию более точно
                    let targetIndex = evt.newIndex;
                    
                    // Подсчитываем сколько выделенных элементов было до целевой позиции
                    let selectedBeforeTarget = 0;
                    for (let i = 0; i < evt.newIndex && i < documentState.order.length; i++) {
                        if (documentState.selectedPages.has(documentState.order[i])) {
                            selectedBeforeTarget++;
                        }
                    }
                    
                    // Корректируем позицию в зависимости от направления движения
                    if (isMovingRight) {
                        // При движении вправо вставляем после целевой позиции
                        targetIndex = evt.newIndex - selectedBeforeTarget + 1;
                    } else {
                        // При движении влево вставляем в целевую позицию
                        targetIndex = evt.newIndex - selectedBeforeTarget;
                    }
                    
                    // Ограничиваем индекс границами массива
                    targetIndex = Math.max(0, Math.min(targetIndex, remainingItems.length));
                    
                    // Собираем финальный массив
                    documentState.order = [
                        ...remainingItems.slice(0, targetIndex),
                        ...selectedItems,
                        ...remainingItems.slice(targetIndex)
                    ];
                    
                    // Снимаем выделение после перемещения
                    documentState.selectedPages.clear();
                    
                    // Обновляем отображение
                    renderPageGrid();
                } else {
                    // Обработка перемещения одного элемента
                    const movedItem = documentState.order.splice(evt.oldIndex, 1)[0];
                    documentState.order.splice(evt.newIndex, 0, movedItem);
                }
                
                sortable.multiDragMode = false;
            }
        });

        showSection('editor');
    }

    /**
     * Отправляет финальное состояние документа на сервер для сборки PDF и TXT.
     */
    async function handleAssembleRequest() {
        setButtonProcessingState(UI.assembleBtn, true);

        const finalPagesData = documentState.order
            .map(filename => documentState.pages[filename])
            .filter(page => !page.deleted);

        try {
            const response = await fetch('/assemble', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    session_id: documentState.sessionId,
                    pages: finalPagesData
                })
            });
            const data = await response.json();
            if (!response.ok) throw new Error(data.error || 'Ошибка при сборке документов.');

            renderDownloadLinks(data.download_links);
            showSection('results');
        } catch(error) {
            showToast(`Ошибка сборки: ${error.message}`);
        } finally {
            setButtonProcessingState(UI.assembleBtn, false);
        }
    }

    // --- 5. ФУНКЦИИ ОБНОВЛЕНИЯ ИНТЕРФЕЙСА (UI) ---

    /**
     * Перерисовывает сетку страниц в соответствии с текущим состоянием.
     */
    function renderPageGrid() {
        UI.pageGrid.innerHTML = '';
        documentState.order.forEach(filename => {
            const page = documentState.pages[filename];
            if (!page) return;

            const card = document.createElement('div');
            card.className = 'page-card';
            card.dataset.filename = filename;
            if (page.deleted) card.classList.add('deleted');
            if (documentState.selectedPages.has(filename)) card.classList.add('selected');

            const imageUrl = `${page.url}?v=${new Date().getTime()}`;

            card.innerHTML = `
                <img src="${imageUrl}" class="page-thumbnail" alt="${filename}" title="Нажмите, чтобы увеличить">
                <div class="page-info" title="${filename}">${truncateFilename(filename)}</div>
                <div class="page-actions">
                    <button class="btn btn-sm btn-rotate" title="Повернуть на 90°"><i class="fas fa-sync-alt"></i></button>
                    <button class="btn btn-sm btn-delete" title="Удалить/Восстановить"><i class="fas ${page.deleted ? 'fa-undo' : 'fa-trash-alt'}"></i></button>
                </div>
            `;

            card.addEventListener('click', (e) => handlePageClick(e, filename));
            card.querySelector('.page-thumbnail').addEventListener('click', (e) => { e.stopPropagation(); openImageModal(imageUrl, filename); });
            card.querySelector('.btn-rotate').addEventListener('click', (e) => { e.stopPropagation(); handleImageAction('rotate', filename); });
            card.querySelector('.btn-delete').addEventListener('click', (e) => { e.stopPropagation(); handleImageAction('delete', filename); });

            UI.pageGrid.appendChild(card);
        });
    }

    /**
     * Отображает указанную секцию и скрывает остальные.
     * @param {string} sectionKey - Ключ секции ('upload', 'processing', 'editor', 'results').
     */
    function showSection(sectionKey) {
        UI.resetButton.style.display = sectionKey === 'upload' ? 'none' : 'block';
        for (const key in UI.sections) {
            UI.sections[key].classList.remove('visible');
        }
        UI.sections[sectionKey].classList.add('visible');
    }

    function updateProgress({ current, total, message }) {
        const percentage = total > 0 ? Math.round((current / total) * 100) : 0;
        UI.progressBar.style.width = `${percentage}%`;
        UI.progressBar.innerText = `${percentage}%`;
        UI.progressText.innerText = message || '';
    }

    function logMessage(message) {
        UI.logContainer.innerHTML += message + '\n';
        UI.logContainer.scrollTop = UI.logContainer.scrollHeight;
    }

    function renderDownloadLinks(links) {
        UI.downloadLinksContainer.innerHTML = `
            <a href="${links.pdf}" class="btn btn-success btn-lg" download>Скачать PDF</a>
            <a href="${links.txt}" class="btn btn-info btn-lg" download>Скачать TXT</a>
        `;
    }

    /**
     * Показывает всплывающее уведомление.
     * @param {string} message - Текст уведомления.
     * @param {string} type - Тип ('error' или 'success'). Пока используется только 'error'.
     */
    function showToast(message, type = 'error') {
        const toast = document.createElement('div');
        toast.className = `toast-notification ${type}`;
        toast.textContent = message;
        UI.toastContainer.appendChild(toast);

        // Показываем toast
        setTimeout(() => toast.classList.add('show'), 10);

        // Скрываем и удаляем через 5 секунд
        setTimeout(() => {
            toast.classList.remove('show');
            toast.addEventListener('transitionend', () => toast.remove());
        }, 5000);
    }

    // --- 6. ОБРАБОТЧИКИ ДЕЙСТВИЙ ПОЛЬЗОВАТЕЛЯ ---

    /**
     * Обрабатывает действия с изображениями (поворот, удаление).
     */
    async function handleImageAction(action, filename) {
        if (action === 'delete') {
            documentState.pages[filename].deleted = !documentState.pages[filename].deleted;
            // При удалении/восстановлении снимаем выделение с этого элемента
            if (documentState.selectedPages.has(filename)) {
                documentState.selectedPages.delete(filename);
            }
            renderPageGrid();
        } else if (action === 'rotate') {
            const card = UI.pageGrid.querySelector(`.page-card[data-filename="${filename}"]`);
            const button = card.querySelector('.btn-rotate');
            button.disabled = true;
            try {
                const response = await fetch(`/rotate/${documentState.sessionId}/${filename}`, { method: 'POST' });
                if (!response.ok) throw new Error('Ошибка при повороте файла.');
                const img = card.querySelector('.page-thumbnail');
                img.src = `${img.src.split('?')[0]}?v=${new Date().getTime()}`; // Обновляем URL для сброса кэша
            } catch (error) {
                showToast(error.message);
            } finally {
                button.disabled = false;
            }
        }
    }

    function handleFileDrop(e) {
        e.preventDefault();
        UI.uploadZone.classList.remove('dragover');
        const files = e.dataTransfer.files;
        if (files.length > 0 && files[0].name.endsWith('.zip')) {
            UI.fileInput.files = files;
            updateFileNameDisplay(files);
        } else {
            showToast('Пожалуйста, перетащите корректный .zip архив.');
        }
    }

    // --- 7. ВСПОМОГАТЕЛЬНЫЕ ФУНКЦИИ ---

    /**
     * Обрезает длинное имя файла посередине, сохраняя начало и конец
     * @param {string} filename - Имя файла
     * @param {number} maxLength - Максимальная длина строки
     * @returns {string} - Обрезанное имя файла
     */
    function truncateFilename(filename, maxLength = 25) {
        if (filename.length <= maxLength) {
            return filename;
        }
        
        // Находим точку для разделения имени и расширения
        const lastDotIndex = filename.lastIndexOf('.');
        const name = lastDotIndex !== -1 ? filename.substring(0, lastDotIndex) : filename;
        const extension = lastDotIndex !== -1 ? filename.substring(lastDotIndex) : '';
        
        const ellipsis = '…';
        const availableLength = maxLength - ellipsis.length - extension.length;
        
        if (availableLength <= 3) {
            // Если места очень мало, показываем только начало
            return filename.substring(0, maxLength - ellipsis.length) + ellipsis;
        }
        
        // Отдаем приоритет началу имени файла
        const frontChars = Math.ceil(availableLength * 0.7); // 70% для начала
        const backChars = availableLength - frontChars;      // 30% для середины имени
        
        if (name.length <= availableLength) {
            return filename; // Умещается без обрезки
        }
        
        const truncatedName = name.substring(0, frontChars) + ellipsis + name.substring(name.length - backChars);
        return truncatedName + extension;
    }

    function updateFileNameDisplay(files) {
        UI.fileNameDisplay.textContent = files.length > 0 ? `Выбранный файл: ${files[0].name}` : '';
    }

    function setButtonProcessingState(button, isProcessing) {
        button.disabled = isProcessing;
        const spinner = button.querySelector('.spinner-border');
        if (spinner) spinner.style.display = isProcessing ? 'inline-block' : 'none';
    }

    function resetUIForProcessing() {
        UI.logContainer.innerHTML = '';
        updateProgress({ current: 0, total: 1, message: '' });
        UI.backToUploadBtn.style.display = 'none';
    }

    let currentImageIndex = 0;

    function openImageModal(src, filename) { 
        // Находим индекс текущего изображения в массиве order
        currentImageIndex = documentState.order.findIndex(f => {
            const page = documentState.pages[f];
            return page && !page.deleted && page.filename === filename;
        });
        
        displayModalImage();
        updateNavigationButtons();
        UI.imageModal.overlay.classList.add('visible'); 
    }
    
    function closeImageModal() { 
        UI.imageModal.overlay.classList.remove('visible'); 
    }
    
    function displayModalImage() {
        const filename = getVisibleImages()[currentImageIndex];
        if (!filename) return;
        
        const page = documentState.pages[filename];
        const imageUrl = `${page.url}?v=${new Date().getTime()}`;
        
        UI.imageModal.content.src = imageUrl;
        UI.imageModal.content.alt = filename;
        UI.imageModal.content.title = filename;
        document.getElementById('modal-filename').textContent = filename;
    }
    
    function getVisibleImages() {
        return documentState.order.filter(filename => {
            const page = documentState.pages[filename];
            return page && !page.deleted;
        });
    }
    
    function updateNavigationButtons() {
        const visibleImages = getVisibleImages();
        UI.imageModal.prevBtn.style.display = visibleImages.length > 1 ? 'block' : 'none';
        UI.imageModal.nextBtn.style.display = visibleImages.length > 1 ? 'block' : 'none';
    }
    
    function showPrevImage() {
        const visibleImages = getVisibleImages();
        if (visibleImages.length <= 1) return;
        
        currentImageIndex = (currentImageIndex - 1 + visibleImages.length) % visibleImages.length;
        displayModalImage();
    }
    
    function showNextImage() {
        const visibleImages = getVisibleImages();
        if (visibleImages.length <= 1) return;
        
        currentImageIndex = (currentImageIndex + 1) % visibleImages.length;
        displayModalImage();
    }
    
    function handleGlobalKeydown(e) {
        // Обработка клавиш в модальном окне
        if (UI.imageModal.overlay.classList.contains('visible')) {
            switch(e.key) {
                case 'Escape':
                    closeImageModal();
                    break;
                case 'ArrowLeft':
                    showPrevImage();
                    break;
                case 'ArrowRight':
                    showNextImage();
                    break;
                case 'r':
                case 'R':
                    rotateModalImage();
                    break;
            }
            return;
        }
        
        // Обработка клавиш в редакторе
        if (UI.sections.editor.classList.contains('visible')) {
            switch(e.key) {
                case 'Escape':
                    // Очищаем все выделения при нажатии ESC
                    if (documentState.selectedPages.size > 0) {
                        clearSelection();
                        e.preventDefault();
                    }
                    break;
            }
        }
    }
    
    function clearSelection() {
        // Снимаем выделение со всех элементов
        documentState.selectedPages.forEach(filename => {
            const card = UI.pageGrid.querySelector(`.page-card[data-filename="${filename}"]`);
            if (card) {
                card.classList.remove('selected');
            }
        });
        documentState.selectedPages.clear();
    }

    async function rotateModalImage() {
        const visibleImages = getVisibleImages();
        const currentFilename = visibleImages[currentImageIndex];
        if (!currentFilename) return;
        
        UI.imageModal.rotateBtn.disabled = true;
        try {
            const response = await fetch(`/rotate/${documentState.sessionId}/${currentFilename}`, { method: 'POST' });
            if (!response.ok) throw new Error('Ошибка при повороте файла.');
            
            // Обновляем изображение в модальном окне
            const imageUrl = `${documentState.pages[currentFilename].url}?v=${new Date().getTime()}`;
            UI.imageModal.content.src = imageUrl;
            
            // Обновляем миниатюру в редакторе
            const card = UI.pageGrid.querySelector(`.page-card[data-filename="${currentFilename}"]`);
            if (card) {
                const img = card.querySelector('.page-thumbnail');
                img.src = imageUrl;
            }
        } catch (error) {
            showToast(error.message);
        } finally {
            UI.imageModal.rotateBtn.disabled = false;
        }
    }

    function handlePageClick(e, filename) {
        if (e.shiftKey) {
            e.preventDefault();
            e.stopPropagation();
            
            const card = UI.pageGrid.querySelector(`.page-card[data-filename="${filename}"]`);
            
            if (documentState.selectedPages.has(filename)) {
                documentState.selectedPages.delete(filename);
                card.classList.remove('selected');
            } else {
                documentState.selectedPages.add(filename);
                card.classList.add('selected');
            }
        }
    }
});