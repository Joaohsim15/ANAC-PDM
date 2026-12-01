#!/bin/sh
# Inicializacao do n8n no Cloud Run: importa os workflows do repositorio,
# publica os que tem gatilho automatico e sobe o servidor.
set -eu

# o socket do Cloud SQL leva alguns segundos para aparecer apos o container subir
sleep 5

echo "[anac] importando workflows de /opt/anac/workflows"
n8n import:workflow --separate --input=/opt/anac/workflows

# publicar = ativar os gatilhos. TF-01 e disparado a mao (gatilho manual), e
# o TF-00 e acionado pelo n8n quando outro workflow falha
for id in AnacTf00Erros001 AnacTf02Saude001 AnacTf03Batch001; do
  n8n publish:workflow --id="${id}" || echo "[anac] aviso: nao publiquei ${id}"
done

exec n8n start
