"""
Upload Validator — valida formato, tamanho e duração de arquivos de mídia
antes de enfileirar para processamento.

Satisfaz: Requirements 1.1, 1.2, 1.3, 1.4, 1.5, 1.9, 1.10, 1.11, 1.12
"""

from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass, field


@dataclass
class ValidationResult:
    """Resultado de uma validação de upload."""

    is_valid: bool
    error_message: str | None = field(default=None)


class UploadValidator:
    """Valida arquivos de mídia antes do upload para processamento.

    Verifica:
    - Formato do arquivo (extensão)
    - Tamanho do arquivo
    - Duração do arquivo (via ffprobe)
    """

    ALLOWED_VIDEO_FORMATS: frozenset = frozenset({"mp4", "mov", "avi", "webm"})
    ALLOWED_AUDIO_FORMATS: frozenset = frozenset({"mp3", "wav", "m4a", "aac"})

    # 2 GB em bytes
    MAX_VIDEO_SIZE_BYTES: int = 2 * 1024 * 1024 * 1024
    # 500 MB em bytes
    MAX_AUDIO_SIZE_BYTES: int = 500 * 1024 * 1024

    MIN_DURATION_SECONDS: int = 30
    MAX_DURATION_SECONDS: int = 3600  # 60 minutos

    def validate(
        self,
        filename: str,
        file_size: int,
        media_type: str,
    ) -> ValidationResult:
        """Valida formato e tamanho de um arquivo de mídia.

        Args:
            filename: Nome do arquivo, incluindo extensão.
            file_size: Tamanho do arquivo em bytes.
            media_type: Tipo de mídia — "video" ou "audio".

        Returns:
            ValidationResult com is_valid=True se o arquivo for válido,
            ou is_valid=False com uma mensagem de erro descritiva.
        """
        # Extrai extensão (lowercase, sem ponto)
        ext = ""
        if "." in filename:
            ext = filename.rsplit(".", 1)[-1].lower()

        if media_type == "video":
            if ext not in self.ALLOWED_VIDEO_FORMATS:
                accepted = ", ".join(sorted(self.ALLOWED_VIDEO_FORMATS))
                return ValidationResult(
                    is_valid=False,
                    error_message=(
                        f"Formato de vídeo '{ext}' não suportado. "
                        f"Formatos aceitos: {accepted}."
                    ),
                )
            max_mb = self.MAX_VIDEO_SIZE_BYTES // (1024 * 1024 * 1024)
            if file_size > self.MAX_VIDEO_SIZE_BYTES:
                return ValidationResult(
                    is_valid=False,
                    error_message=(
                        f"O arquivo de vídeo excede o tamanho máximo permitido de "
                        f"{max_mb} GB "
                        f"({self.MAX_VIDEO_SIZE_BYTES:,} bytes). "
                        f"Tamanho enviado: {file_size:,} bytes."
                    ),
                )

        elif media_type == "audio":
            if ext not in self.ALLOWED_AUDIO_FORMATS:
                accepted = ", ".join(sorted(self.ALLOWED_AUDIO_FORMATS))
                return ValidationResult(
                    is_valid=False,
                    error_message=(
                        f"Formato de áudio '{ext}' não suportado. "
                        f"Formatos aceitos: {accepted}."
                    ),
                )
            max_mb = self.MAX_AUDIO_SIZE_BYTES // (1024 * 1024)
            if file_size > self.MAX_AUDIO_SIZE_BYTES:
                return ValidationResult(
                    is_valid=False,
                    error_message=(
                        f"O arquivo de áudio excede o tamanho máximo permitido de "
                        f"{max_mb} MB "
                        f"({self.MAX_AUDIO_SIZE_BYTES:,} bytes). "
                        f"Tamanho enviado: {file_size:,} bytes."
                    ),
                )

        else:
            return ValidationResult(
                is_valid=False,
                error_message=(
                    f"Tipo de mídia '{media_type}' inválido. "
                    "Use 'video' ou 'audio'."
                ),
            )

        return ValidationResult(is_valid=True)

    def probe_duration(self, file_path: str) -> float:
        """Obtém a duração de um arquivo de mídia usando ffprobe.

        Args:
            file_path: Caminho para o arquivo de mídia no sistema de arquivos.

        Returns:
            Duração do arquivo em segundos (float).

        Raises:
            ValueError: Se o ffprobe falhar ou retornar dados inválidos.
        """
        cmd = [
            "ffprobe",
            "-v", "quiet",
            "-print_format", "json",
            "-show_format",
            file_path,
        ]

        try:
            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=30,
            )
        except FileNotFoundError:
            raise ValueError(
                "ffprobe não encontrado. Certifique-se de que o ffmpeg está instalado "
                "e disponível no PATH do sistema."
            )
        except subprocess.TimeoutExpired:
            raise ValueError(
                f"ffprobe excedeu o tempo limite ao analisar o arquivo: {file_path}"
            )

        if result.returncode != 0:
            stderr = result.stderr.strip()
            raise ValueError(
                f"ffprobe falhou ao analisar o arquivo '{file_path}' "
                f"(código de saída {result.returncode}). "
                f"Detalhes: {stderr}"
            )

        try:
            data = json.loads(result.stdout)
        except json.JSONDecodeError as exc:
            raise ValueError(
                f"ffprobe retornou JSON inválido para o arquivo '{file_path}': {exc}"
            )

        try:
            duration = float(data["format"]["duration"])
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError(
                f"ffprobe não retornou informação de duração válida para "
                f"'{file_path}': {exc}"
            )

        return duration

    def validate_duration(self, duration: float) -> ValidationResult:
        """Valida se a duração de um arquivo de mídia está dentro dos limites.

        Args:
            duration: Duração do arquivo em segundos.

        Returns:
            ValidationResult com is_valid=True se a duração for válida,
            ou is_valid=False com uma mensagem de erro descritiva.
        """
        if duration < self.MIN_DURATION_SECONDS:
            return ValidationResult(
                is_valid=False,
                error_message=(
                    f"A duração do arquivo ({duration:.1f}s) é inferior ao mínimo "
                    f"exigido de {self.MIN_DURATION_SECONDS} segundos."
                ),
            )

        if duration > self.MAX_DURATION_SECONDS:
            max_minutes = self.MAX_DURATION_SECONDS // 60
            return ValidationResult(
                is_valid=False,
                error_message=(
                    f"A duração do arquivo ({duration:.1f}s) excede o máximo "
                    f"permitido de {max_minutes} minutos "
                    f"({self.MAX_DURATION_SECONDS} segundos)."
                ),
            )

        return ValidationResult(is_valid=True)
