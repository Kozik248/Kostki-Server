#!/bin/bash
set -euo pipefail
export PATH=/usr/sbin:/usr/bin:/sbin:/bin
[[ $# == 2 ]] || exit 2
case "$1/$2" in
  master/logs|world/logs|update/logs)
    exec journalctl -u "kostki-$1.service" --lines=100 -o short-iso --no-pager --quiet ;;
  master/start|master/stop|master/restart|world/start|world/stop|world/restart|update/start)
    exec systemctl --no-block "$2" "kostki-$1.service" ;;
  *) exit 2 ;;
esac
