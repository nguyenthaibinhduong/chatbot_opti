#!/bin/sh
# Khởi động web OptiBot trong container (Render hoặc docker run).
set -eu

# Làm mới bài Help Center từ seed/ đã thu thập lúc build. Chỉ thay data/en-us và
# catalog.csv, giữ nguyên chat.sqlite3, custom/ và assistant.json khi gắn ổ đĩa bền vững.
mkdir -p data runs
rm -rf data/en-us
cp -R seed/en-us data/en-us
cp seed/catalog.csv data/catalog.csv

# Một tiến trình duy nhất: giới hạn tốc độ và SQLite đều giữ trạng thái trong tiến trình.
exec uvicorn app:app --host 0.0.0.0 --port "${PORT:-8080}"
