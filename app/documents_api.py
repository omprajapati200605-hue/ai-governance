import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from sqlalchemy.orm import Session

from .auth import current_user
from .db import get_db
from .models import AuditLog, Department, Document, DocumentChunk, User
from .rbac import is_manager
from .document_processor import extract_text, split_into_chunks, generate_embeddings

router = APIRouter(prefix="/documents", tags=["documents"])

STORAGE_DIR = Path(r"D:\AI-Governance-NLP\documents")
MAX_UPLOAD_BYTES = 10 * 1024 * 1024
ALLOWED_EXTENSIONS = {".pdf", ".docx", ".txt"}


@router.post("/upload")
def upload_document(
    file: UploadFile = File(...),
    department_id: int | None = Form(None),
    u: User = Depends(current_user),
    db: Session = Depends(get_db)
):
    if is_manager(u):
        if department_id is None:
            raise HTTPException(400, "Select a department for this document.")
        target_department_id = department_id
    else:
        if u.department_id is None:
            raise HTTPException(403, "You are not assigned to a department.")
        target_department_id = u.department_id

    department = db.get(Department, target_department_id)

    if not department or department.company_id != u.company_id:
        raise HTTPException(403, "Department is not available in your company.")

    original_name = Path(file.filename or "").name
    extension = Path(original_name).suffix.lower()

    if not original_name or extension not in ALLOWED_EXTENSIONS:
        raise HTTPException(400, "Only PDF, DOCX and TXT files are supported.")

    STORAGE_DIR.mkdir(parents=True, exist_ok=True)

    stored_name = f"{uuid.uuid4().hex}{extension}"
    saved_path = STORAGE_DIR / stored_name

    total_size = 0

    try:
        with saved_path.open("wb") as destination:
            while True:
                data = file.file.read(1024 * 1024)
                if not data:
                    break

                total_size += len(data)

                if total_size > MAX_UPLOAD_BYTES:
                    raise HTTPException(413, "Maximum upload size is 10 MB.")

                destination.write(data)

        if total_size == 0:
            raise HTTPException(400, "The uploaded file is empty.")

        text = extract_text(str(saved_path), file.content_type or "")

        if not text.strip():
            raise HTTPException(422, "No readable text found in the document.")

        chunks = split_into_chunks(text)

        if not chunks:
            raise HTTPException(422, "Document contains no usable text.")

        embeddings = generate_embeddings(chunks)

        if len(chunks) != len(embeddings):
            raise RuntimeError("Embedding count does not match chunk count.")

        document = Document(
            company_id=u.company_id,
            department_id=target_department_id,
            uploaded_by=u.id,
            filename=original_name,
            file_path=str(saved_path),
            file_type=extension
        )

        db.add(document)
        db.flush()

        for index, (chunk, embedding) in enumerate(zip(chunks, embeddings)):
            db.add(
                DocumentChunk(
                    document_id=document.id,
                    chunk_index=index,
                    content=chunk,
                    embedding=embedding
                )
            )

        db.add(
            AuditLog(
                actor_id=u.id,
                action="document_uploaded",
                target=str(document.id),
                detail={
                    "filename": original_name,
                    "department_id": target_department_id,
                    "chunks": len(chunks),
                    "size_bytes": total_size
                }
            )
        )

        db.commit()

        return {
            "success": True,
            "document_id": document.id,
            "filename": original_name,
            "department_id": target_department_id,
            "chunks_created": len(chunks),
            "message": "Document uploaded and indexed successfully."
        }

    except HTTPException:
        db.rollback()
        saved_path.unlink(missing_ok=True)
        raise

    except Exception:
        db.rollback()
        saved_path.unlink(missing_ok=True)
        raise HTTPException(500, "Document processing failed. No document was saved.")

    finally:
        file.file.close()

# ---------- NLP semantic document search ----------

from math import sqrt
from sqlalchemy import select


def cosine_similarity(vector_a: list[float], vector_b: list[float]) -> float:
    if len(vector_a) != len(vector_b):
        return 0.0

    dot_product = sum(a * b for a, b in zip(vector_a, vector_b))
    norm_a = sqrt(sum(a * a for a in vector_a))
    norm_b = sqrt(sum(b * b for b in vector_b))

    if norm_a == 0 or norm_b == 0:
        return 0.0

    return dot_product / (norm_a * norm_b)


@router.get("/search")
def search_documents(
    query: str,
    top_k: int = 5,
    u: User = Depends(current_user),
    db: Session = Depends(get_db)
):
    query = query.strip()

    if not query:
        raise HTTPException(400, "Search query cannot be empty.")

    if len(query) > 2000:
        raise HTTPException(400, "Search query is too long.")

    top_k = max(1, min(top_k, 10))

    if not u.company_id:
        raise HTTPException(403, "User is not assigned to a company.")

    if not is_manager(u) and u.department_id is None:
        raise HTTPException(403, "You are not assigned to a department.")

    statement = (
        select(DocumentChunk, Document.filename, Document.department_id)
        .join(Document, Document.id == DocumentChunk.document_id)
        .where(Document.company_id == u.company_id)
    )

    if not is_manager(u):
        statement = statement.where(Document.department_id == u.department_id)

    rows = db.execute(statement).all()

    if not rows:
        return {
            "success": True,
            "query": query,
            "results": [],
            "message": "No accessible indexed documents found."
        }

    query_embedding = generate_embeddings([query])[0]

    matches = []

    for chunk, filename, department_id in rows:
        score = cosine_similarity(query_embedding, chunk.embedding)

        matches.append({
            "document_id": chunk.document_id,
            "filename": filename,
            "department_id": department_id,
            "chunk_index": chunk.chunk_index,
            "content": chunk.content,
            "similarity_score": round(score, 4)
        })

    matches.sort(key=lambda item: item["similarity_score"], reverse=True)

    return {
        "success": True,
        "query": query,
        "results": matches[:top_k],
        "total_chunks_searched": len(rows)
    }
