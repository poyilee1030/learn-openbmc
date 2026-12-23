python3 demo/record.py /tmp/rec.json
wc -c /tmp/rec.json; echo @@REC; gzip -9c /tmp/rec.json | base64 -w 300; echo @@END
