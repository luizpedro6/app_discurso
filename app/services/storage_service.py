"""Storage service — abstração sobre S3-compatible object storage (boto3).

Responsável por upload, download e remoção de arquivos de mídia.

Requirements: 8.1, 8.2
"""

from __future__ import annotations

import boto3
from botocore.client import Config

from app.config import settings


class StorageService:
    """Encapsula operações de object storage via boto3.

    Usa as configurações de ``settings`` para conectar ao bucket S3-compatible
    (ex.: MinIO em desenvolvimento, AWS S3 em produção).
    """

    def __init__(self) -> None:
        self._client = boto3.client(
            "s3",
            endpoint_url=settings.S3_ENDPOINT,
            aws_access_key_id=settings.S3_ACCESS_KEY,
            aws_secret_access_key=settings.S3_SECRET_KEY,
            config=Config(signature_version="s3v4"),
        )
        self._bucket = settings.S3_BUCKET

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def upload_file(self, file_path: str, key: str) -> str:
        """Faz upload de um arquivo local para o bucket S3.

        Args:
            file_path: Caminho absoluto do arquivo no sistema de arquivos local.
            key: Chave de destino no bucket (ex.: ``"uploads/uuid/video.mp4"``).

        Returns:
            A mesma *key* passada como argumento, confirmando o destino.

        Raises:
            botocore.exceptions.BotoCoreError: Em caso de falha de comunicação
                com o serviço de storage.
        """
        self._client.upload_file(
            Filename=file_path,
            Bucket=self._bucket,
            Key=key,
        )
        return key

    def download_file(self, key: str, dest_path: str) -> None:
        """Baixa um arquivo do bucket S3 para o sistema de arquivos local.

        Args:
            key: Chave do objeto no bucket.
            dest_path: Caminho de destino no sistema de arquivos local.

        Raises:
            botocore.exceptions.BotoCoreError: Em caso de falha de comunicação.
            botocore.exceptions.ClientError: Se o objeto não existir no bucket.
        """
        self._client.download_file(
            Bucket=self._bucket,
            Key=key,
            Filename=dest_path,
        )

    def delete_file(self, key: str) -> None:
        """Remove um objeto do bucket S3.

        Args:
            key: Chave do objeto a ser removido.

        Raises:
            botocore.exceptions.BotoCoreError: Em caso de falha de comunicação.
        """
        self._client.delete_object(
            Bucket=self._bucket,
            Key=key,
        )
