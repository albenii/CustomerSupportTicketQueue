# Как запускать и что скриншотить

Откройте отдельный проект PyCharm с этой папкой, не заменяйте прошлые лабораторные. Установите зависимости: `python -m pip install -r requirements.txt`. Закройте старые серверы через Ctrl+C.

## Самый быстрый способ проверить всё

В терминале из папки проекта (без уже запущенных серверов):

```bash
python demo_test.py
```

Будут видны TEST 1–8, реальные HTTP-ответы и PASS. Сохраните logs/combined.log: это общий лог с исходными логами сервисов. Скриншоты автоматической проверки можно сделать после завершения, прокручивая вывод. Для защиты удобнее ручной вариант ниже.

## Ручная демонстрация

В 3 разных вкладках терминала:
```bash
python ticket_queue.py
```
```bash
python gateway.py
```
```bash
python worker.py --name worker-A --port 5003
```

Worker B пока не запускайте, чтобы гарантированно остановить именно Worker A во время обработки. Четвёртая вкладка — для curl.

**Скриншот 1:** три сервиса на разных портах, команда `curl http://127.0.0.1:5001/stats` показывает пустую очередь.

### Test 1. Normal submission

```bash
curl -i -X POST http://127.0.0.1:5001/tickets -H "Content-Type: application/json" -d '{"request_id":"REQ-001","customer":"Alice","subject":"Login problem","message":"Cannot sign in"}'
sleep 2
curl http://127.0.0.1:5001/tickets/T-001
```

**Скриншот 2:** HTTP 201, T-001, QUEUED → COMPLETED, attempts=1, completion_count=1.

### Test 2. Independent request

```bash
curl -i -X POST http://127.0.0.1:5001/tickets -H "Content-Type: application/json" -d '{"request_id":"REQ-002","customer":"Bob","subject":"Password reset","message":"Reset password"}'
sleep 2
curl http://127.0.0.1:5001/tickets/T-002
curl http://127.0.0.1:5001/stats
```

**Скриншот 3:** другой ticket_id, total=2, completed=2.

### Test 3. Retry after lost response

Вставьте блок целиком (первый curl намеренно завершается ошибкой таймаута, но заявка уже сохранена):

```bash
curl --max-time 1 -i -X POST http://127.0.0.1:5001/tickets -H "X-Demo-Delay: yes" -H "Content-Type: application/json" -d '{"request_id":"REQ-003","customer":"Alice","subject":"Account blocked","message":"Please unblock"}'
curl -i -X POST http://127.0.0.1:5001/tickets -H "Content-Type: application/json" -d '{"request_id":"REQ-003","customer":"Alice","subject":"Account blocked","message":"Please unblock"}'
curl -i -X POST http://127.0.0.1:5001/tickets -H "Content-Type: application/json" -d '{"request_id":"REQ-003","customer":"Alice","subject":"Account blocked","message":"Please unblock"}'
curl http://127.0.0.1:5001/stats
```

**Скриншот 4:** timeout, HTTP 200, duplicate=true, одинаковый T-003 и total=3. В Queue видны ENQUEUE и DEDUP.

### Test 4. Delay

```bash
curl -X PUT http://127.0.0.1:5003/delay -H "Content-Type: application/json" -d '{"delay":3}'
curl -X POST http://127.0.0.1:5001/tickets -H "Content-Type: application/json" -d '{"request_id":"REQ-004","customer":"Bob","subject":"Slow request","message":"Processing delay"}'
sleep 1
curl http://127.0.0.1:5001/tickets/T-004
curl http://127.0.0.1:5003/health
sleep 4
curl http://127.0.0.1:5001/tickets/T-004
```

**Скриншот 5:** PROCESSING, здоровый Worker A, затем COMPLETED (attempts=1).

### Tests 5–6. Failure and failover

В терминале curl:
```bash
curl -X PUT http://127.0.0.1:5003/delay -H "Content-Type: application/json" -d '{"delay":30}'
curl -X POST http://127.0.0.1:5001/tickets -H "Content-Type: application/json" -d '{"request_id":"REQ-005","customer":"Alice","subject":"Worker failure","message":"Must not be lost"}'
sleep 1
curl http://127.0.0.1:5001/tickets/T-005
```

Убедитесь, что PROCESSING, worker-A, attempts=1. В терминале Worker A нажмите Ctrl+C до окончания работы. Queue и Gateway НЕ останавливайте. Если 8 секунд уже прошло, заявка может быть QUEUED — это тоже нормально: срок аренды истёк, но заявка сохранена.

```bash
curl http://127.0.0.1:5003/health
curl http://127.0.0.1:5001/tickets/T-005
```

**Скриншот 6:** Worker A остановлен, Connection refused, T-005 всё ещё в очереди, completion_count=0.

Откройте отдельный терминал и запустите Worker B:
```bash
python worker.py --name worker-B --port 5004
```

В терминале curl:
```bash
sleep 10
curl http://127.0.0.1:5001/tickets/T-005
curl http://127.0.0.1:5001/stats
```

**Скриншот 7:** Queue log LEASE EXPIRED → CLAIM worker-B → ACK; T-005 COMPLETED, attempts=2, completion_count=1. Ticket ID тот же!

### Test 7. Recovery, new request

```bash
curl -X POST http://127.0.0.1:5001/tickets -H "Content-Type: application/json" -d '{"request_id":"REQ-006","customer":"Bob","subject":"Billing","message":"Payment question"}'
sleep 2
curl http://127.0.0.1:5001/tickets/T-006
curl http://127.0.0.1:5001/stats
```

**Скриншот 8:** Worker B обработал новый запрос, total=6, completed=6, queued=0, processing=0.

### Test 8. Дополнительная проверка конфликтующего ID

```bash
curl -i -X POST http://127.0.0.1:5001/tickets -H "Content-Type: application/json" -d '{"request_id":"REQ-001","customer":"Alice","subject":"Different","message":"Different content"}'
curl http://127.0.0.1:5001/stats
```

**Скриншот 9 (дополнительно):** 409, количество заявок не увеличилось.

Если начали заново, остановите все сервисы и запустите их с нуля: состояние хранится в памяти. Для презентации используйте самые информативные скриншоты, не больше 8 слайдов. Для отчёта не придумывайте результаты: приложите собственные скриншоты или запустите demo_test.py, сохраните общий лог и обновите фактические значения.
