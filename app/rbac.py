"""RBAC = what your role allows. ABAC = attributes decide too (your department vs the resource's department)."""
from .models import Client, Conversation, User
def role_names(u: User) -> set[str]: return {r.name for r in u.roles}
def is_manager(u): return "manager" in role_names(u)
def is_head(u): return "department_head" in role_names(u)
def can_view_department(u, dept_id): return is_manager(u) or u.department_id == dept_id
def can_manage_department(u, dept_id): return is_manager(u) or (is_head(u) and u.department_id == dept_id)
def can_view_user(u, t: User): return is_manager(u) or u.id == t.id or (is_head(u) and t.department_id == u.department_id)
def can_view_client(u, c: Client): return is_manager(u) or u.department_id == c.department_id
def can_view_conversation(u, c: Conversation): return is_manager(u) or c.user_id == u.id or (is_head(u) and c.department_id == u.department_id)
def scope_conversations(q, u):
    """Limit a Conversation query to what this user may see."""
    if is_manager(u): return q
    if is_head(u): return q.where(Conversation.department_id == u.department_id)
    return q.where(Conversation.user_id == u.id)
