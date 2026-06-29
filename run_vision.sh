#!/usr/bin/env bash
cd /mnt/projects/dev/cigarscanner-db
export PYTHONPATH=/mnt/projects/dev/cigar-aficionado-db
export HF_HOME=/mnt/projects/cache/huggingface
export PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True
nohup setsid /mnt/projects/dev/cigar-aficionado-db/.venv/bin/python -u vision_enrich.py >> data/vision.log 2>&1 < /dev/null &
echo "launched vision PID $!"
