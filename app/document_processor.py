from pathlib import Path
from pypdf import PdfReader
from docx import Document as WordDocument
from fastembed import TextEmbedding

MODEL_PATH = r"D:\AI-Governance-NLP\models"
MODEL_NAME = "BAAI/bge-small-en-v1.5"

_embedding_model = None


def get_embedding_model():
    global _embedding_model

    if _embedding_model is None:
        _embedding_model = TextEmbedding(
            model_name=MODEL_NAME,
            cache_dir=MODEL_PATH,
            threads=2
        )

    return _embedding_model


def extract_text(file_path: str, file_type: str) -> str:
    path = Path(file_path)
    extension = path.suffix.lower()

    if extension == ".pdf" or file_type == "application/pdf":
        reader = PdfReader(str(path))
        return "\n".join(page.extract_text() or "" for page in reader.pages)

    if extension == ".docx":
        document = WordDocument(str(path))
        return "\n".join(
            paragraph.text for paragraph in document.paragraphs
        )

    if extension == ".txt":
        return path.read_text(encoding="utf-8", errors="replace")

    raise ValueError("Unsupported file type. Use PDF, DOCX, or TXT.")


def split_into_chunks(text: str, chunk_size: int = 1200, overlap: int = 200):
    text = " ".join(text.split())

    if not text:
        return []

    if chunk_size <= 0 or overlap < 0 or overlap >= chunk_size:
        raise ValueError("Invalid chunk size or overlap.")

    chunks = []
    start = 0

    while start < len(text):
        end = min(start + chunk_size, len(text))
        chunks.append(text[start:end])

        if end == len(text):
            break

        start = end - overlap

    return chunks


def generate_embeddings(chunks: list[str]) -> list[list[float]]:
    if not chunks:
        return []

    model = get_embedding_model()
    vectors = model.embed(chunks)

    return [vector.tolist() for vector in vectors]
