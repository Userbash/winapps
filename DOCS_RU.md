# WinApps Podman - Документация на русском языке

## Обзор проекта

WinApps Podman - это решение для запуска Windows-приложений на иммутабельных системах Fedora (Silverblue, Bazzite) с использованием исключительно Podman-контейнеров без модификации хостовой системы.

---

## Архитектура системы

```
┌─────────────────────────────────────────────────────────────────┐
│                 Хост-система (Bazzite/Silverblue)               │
│         Wayland │ Pipewire │ SELinux │ Иммутабельный корень     │
├─────────────────────────────────────────────────────────────────┤
│                                                                 │
│   ┌──────────────────────┐      ┌────────────────────────────┐  │
│   │   Windows VM         │      │   Клиент WinApps           │  │
│   │   (dockur/windows)   │◄─────│   (FreeRDP3 контейнер)     │  │
│   │                      │ RDP  │                            │  │
│   │   IP: 127.0.0.1      │      │   - Wayland сокет          │  │
│   │   Порт: 3389         │      │   - Pipewire аудио         │  │
│   │   KVM ускорение      │      │   - GPU проброс            │  │
│   └──────────────────────┘      └────────────────────────────┘  │
│                                                                 │
└─────────────────────────────────────────────────────────────────┘
```

---

## Структура файлов

### vm/compose.yaml
**Назначение:** Определение контейнера Windows VM

**Ключевые параметры:**
| Параметр | Значение | Описание |
|----------|----------|----------|
| `image` | `ghcr.io/dockur/windows:latest` | Образ Windows от dockur |
| `MANUAL` | `N` | Автоматическая установка без вмешательства |
| `VERSION` | `win11` | Версия Windows (win11, win10, ltsc10) |
| `network_mode` | `host` | Прямой доступ к RDP на 127.0.0.1 |
| `USERNAME` | `WinApps` | Имя пользователя Windows |
| `PASSWORD` | `winapps` | Пароль пользователя |
| `RDP` | `Y` | Автоматическое включение RDP |
| `volumes` | `./storage:/storage:Z` | Хранилище с SELinux меткой |
| `devices` | `/dev/kvm` | KVM ускорение виртуализации |
| `cap_add` | `NET_ADMIN` | Сетевые возможности для VM |

**Действия:**
1. Запускает QEMU/KVM виртуальную машину внутри контейнера
2. Автоматически устанавливает Windows
3. Настраивает RDP доступ
4. Сохраняет данные в `./storage`

---

### client/Containerfile
**Назначение:** Сборка клиентского контейнера с FreeRDP3

**Устанавливаемые пакеты:**
| Пакет | Назначение |
|-------|------------|
| `freerdp` | RDP клиент версии 3.x |
| `python3` | Скриптинг |
| `nmap-ncat` | Проверка доступности портов |
| `libnotify` | Уведомления на рабочем столе |
| `git` | Клонирование репозитория winapps |
| `icoutils` | Извлечение иконок из .exe |
| `ImageMagick` | Обработка изображений |
| `pipewire-libs` | Аудио через Pipewire |
| `wayland-utils` | Поддержка Wayland |

**Действия:**
1. Устанавливает зависимости из репозиториев Fedora
2. Клонирует официальный репозиторий WinApps
3. Подготавливает структуру для UID маппинга (`--userns=keep-id`)
4. Копирует entrypoint.sh для обработки RDP соединений

---

### client/entrypoint.sh
**Назначение:** Точка входа контейнера, управление RDP соединением

**Функции:**

#### `build_freerdp_cmd()`
Формирует команду FreeRDP с параметрами:
- `/v:IP:PORT` - адрес подключения
- `/u:USER /p:PASS` - аутентификация
- `/dynamic-resolution` - динамическое разрешение
- `/gfx:AVC444` - H.264 видеокодек
- `/sound:sys:pulse` - аудио через PulseAudio/Pipewire
- `/cert:ignore` - игнорирование сертификатов (localhost)
- `/app:"program"` - RemoteApp режим для отдельных приложений

#### `wait_for_rdp()`
Ожидает доступности RDP порта:
- Максимум 30 попыток
- Интервал 2 секунды
- Уведомление при ошибке через libnotify

#### `main()`
1. Проверяет доступность RDP
2. Строит команду FreeRDP
3. Выводит отладочную информацию
4. Запускает подключение

---

### scripts/setup.py
**Назначение:** Главный оркестратор развертывания

**Классы и функции:**

#### Класс `Config`
Центральная конфигурация:
```python
PROJECT_ROOT    # Корень проекта
VM_DIR          # Директория VM (vm/)
CLIENT_DIR      # Директория клиента (client/)
CONFIG_DIR      # ~/.config/winapps
DESKTOP_DIR     # ~/.local/share/applications
RDP_IP          # 127.0.0.1
RDP_PORT        # 3389
RDP_USER        # WinApps
RDP_PASS        # winapps
```

#### Предварительные проверки

**`check_kvm_access()`**
- Проверяет существование `/dev/kvm`
- Проверяет права доступа на чтение/запись
- Рекомендует `usermod -aG kvm $USER` при ошибке

**`check_podman()`**
- Проверяет наличие `podman` в PATH
- Выполняет `podman version` для валидации

**`check_podman_compose()`**
- Ищет `podman-compose`
- Fallback на прямые `podman run` команды

#### Развертывание VM

**`start_windows_vm()`**
1. Проверяет существование compose.yaml
2. Создает директорию storage/
3. Проверяет статус существующего контейнера
4. Запускает через podman-compose или podman run
5. Использует параметры: host network, /dev/kvm, SELinux :Z

**`wait_for_rdp()`**
1. Открывает TCP сокет к 127.0.0.1:3389
2. Таймаут 600 секунд (первая загрузка Windows)
3. Проверка каждые 5 секунд
4. Дополнительные 30 секунд после открытия порта

#### Сборка клиента

**`build_client_container()`**
- Выполняет `podman build -t winapps-client:latest`
- Использует client/Containerfile

#### Генерация конфигурации

**`generate_winapps_config()`**
Создает `~/.config/winapps/winapps.conf`:
```bash
RDP_IP="127.0.0.1"
RDP_PORT="3389"
RDP_USER="WinApps"
RDP_PASS="winapps"
FREERDP_COMMAND="xfreerdp3"
```

#### Интеграция с рабочим столом

**`create_desktop_entry(app_id, app_info)`**
Создает .desktop файл:
```ini
[Desktop Entry]
Name=Application (WinApps)
Exec=/path/to/run_winapps.sh app.exe
Icon=icon-name
Type=Application
Categories=...
```

**Предустановленные приложения:**
- explorer, notepad, cmd, powershell
- calc, mspaint
- winword, excel, powerpnt, outlook (Office)

---

### scripts/wrappers/run_winapps.sh
**Назначение:** Универсальный лаунчер Windows приложений

**Проверки:**
- `check_dependencies()` - наличие podman
- `check_image()` - существование образа winapps-client
- `check_rdp()` - доступность порта 3389

**Монтирование сокетов:**

| Сокет | Путь | Назначение |
|-------|------|------------|
| Wayland | `$XDG_RUNTIME_DIR/$WAYLAND_DISPLAY` | Графика Wayland |
| X11 | `/tmp/.X11-unix` | Fallback для X11/Xwayland |
| Pipewire | `$XDG_RUNTIME_DIR/pipewire-0` | Аудио сервер |
| PulseAudio | `$XDG_RUNTIME_DIR/pulse` | Совместимость аудио |
| DRI | `/dev/dri` | GPU ускорение |

**Флаги Podman:**
```bash
--rm                    # Удаление после выхода
--userns=keep-id        # Сохранение UID пользователя
--network=host          # Доступ к localhost RDP
--security-opt=label=type:container_runtime_t  # SELinux
-v path:path:Z          # SELinux контекст для томов
```

---

## Порядок выполнения

### Установка

```bash
# 1. Клонирование репозитория
git clone https://github.com/user/winapp.git
cd winapp

# 2. Проверка доступа к KVM
groups | grep kvm
# Если нет: sudo usermod -aG kvm $USER && logout

# 3. Запуск установки
python3 scripts/setup.py
```

### Этапы setup.py

1. **Pre-flight** - проверка KVM, Podman
2. **Build client** - сборка FreeRDP контейнера
3. **Start VM** - запуск Windows VM
4. **Wait RDP** - ожидание загрузки Windows (5-10 мин)
5. **Generate config** - создание winapps.conf
6. **Create shortcuts** - .desktop файлы

### Использование

```bash
# Полный рабочий стол Windows
./scripts/wrappers/run_winapps.sh desktop

# Конкретное приложение
./scripts/wrappers/run_winapps.sh notepad.exe
./scripts/wrappers/run_winapps.sh "C:\Program Files\App\app.exe"

# Через меню приложений
# Ярлыки в ~/.local/share/applications/winapps-*.desktop
```

---

## Управление VM

```bash
# Просмотр логов
podman logs -f winapps-windows

# Остановка
podman stop winapps-windows

# Запуск
podman start winapps-windows

# Перезапуск
podman restart winapps-windows

# Удаление (данные сохраняются в storage/)
podman rm -f winapps-windows

# Полное удаление с данными
podman rm -f winapps-windows && rm -rf storage/
```

---

## Устранение неполадок

### Ошибка доступа к /dev/kvm
```bash
sudo usermod -aG kvm $USER
# Перелогиньтесь
```

### RDP недоступен
```bash
# Проверка контейнера
podman ps | grep winapps-windows

# Просмотр логов
podman logs winapps-windows

# Проверка порта
nc -zv 127.0.0.1 3389
```

### Нет звука
```bash
# Проверка Pipewire
systemctl --user status pipewire

# Проверка сокета
ls -la $XDG_RUNTIME_DIR/pipewire-0
```

### SELinux блокировки
```bash
# Просмотр блокировок
sudo ausearch -m avc -ts recent

# Генерация политики
sudo ausearch -m avc | audit2allow -M winapps
sudo semodule -i winapps.pp
```

---

## Тестирование

### Синтаксис Python
```bash
python3 -m py_compile scripts/setup.py
```

### Синтаксис Bash
```bash
bash -n scripts/wrappers/run_winapps.sh
bash -n client/entrypoint.sh
```

### Проверка статуса
```bash
python3 scripts/setup.py --status
```

### Валидация YAML
```bash
python3 -c "import yaml; yaml.safe_load(open('vm/compose.yaml'))"
```

---

## Безопасность

- Все тома монтируются с флагом `:Z` для SELinux
- Контейнер использует `--userns=keep-id` для правильного маппинга UID
- SELinux контекст `container_runtime_t` для совместимости
- Пароли хранятся в конфигурационных файлах (измените для продакшена)
- Сеть host mode только для localhost RDP (не внешняя)

---

## Лицензия

MIT License - см. файл LICENSE
