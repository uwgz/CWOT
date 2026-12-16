"""Messages (app/models/business/message.py): who can be written to, the conversations, unread counts, reading."""
from sqlalchemy import and_, case, func, or_
from sqlalchemy.orm import joinedload

from app.extensions import db
from app.models import Message, MessageRead, User
from app.models.business.message import EVERYONE, MESSAGE_MAX
from app.utils.tenant import for_business

PAGE = 100


class MessageError(ValueError):
    pass


def people(user):
    """Everyone the person can write to: the other active accounts of the business, by name."""
    return (for_business(User, user.business_id)
            .filter(User.id != user.id, User.is_active_account.is_(True))
            .order_by(User.full_name).all())


def peer_code(business_id, peer_id):
    """The code in a conversation's address (/messages/kqvrtdxwmh), never a number from the database:
    one for the Everyone conversation of a business, one per person. Always the same, so links keep working."""
    import hashlib
    import hmac

    from flask import current_app

    key = (current_app.config.get("SECRET_KEY") or "countwell").encode()
    what = f"messages:{business_id}:{'everyone' if peer_id == EVERYONE else peer_id}".encode()
    digest = hmac.new(key, what, hashlib.sha256).digest()
    return "".join("abcdefghijkmnpqrstuvwxyz"[b % 24] for b in digest[:10])     # letters only (no l / o)


def peer_of(user, code):
    """A conversation's code → (EVERYONE, None) or (the person's id, the person). (None, None) if it isn't one."""
    code = (code or "").strip().lower()
    if len(code) != 10:
        return None, None
    if code == peer_code(user.business_id, EVERYONE):
        return EVERYONE, None
    for other in people(user):                       # a business has a few dozen people at most
        if peer_code(user.business_id, other.id) == code:
            return other.id, other
    return None, None


def _thread(user, peer_id):
    q = for_business(Message, user.business_id)
    if peer_id == EVERYONE:
        return q.filter(Message.recipient_id.is_(None))
    return q.filter(or_(and_(Message.sender_id == user.id, Message.recipient_id == peer_id),
                        and_(Message.sender_id == peer_id, Message.recipient_id == user.id)))


def thread(user, peer_id, after=0):
    """The last 100 messages of a conversation (oldest first), or only those newer than `after`."""
    q = _thread(user, peer_id).options(joinedload(Message.sender), joinedload(Message.reply_to))
    if after:
        return q.filter(Message.id > after).order_by(Message.id).limit(PAGE).all()
    rows = q.order_by(Message.id.desc()).limit(PAGE).all()
    return rows[::-1]


def send(user, peer_id, body, reply_to=None):
    """A new message; reply_to: the id of a message of the same conversation it answers (shown quoted above it)."""
    body = (body or "").strip()
    if not body:
        raise MessageError("Write a message first.")
    if len(body) > MESSAGE_MAX:
        raise MessageError(f"A message can be at most {MESSAGE_MAX:,} characters.")
    original = find_in_thread(user, peer_id, reply_to) if reply_to else None     # (another conversation's: ignored)
    msg = Message(business_id=user.business_id, sender_id=user.id, sender_name=user.full_name,
                  recipient_id=None if peer_id == EVERYONE else peer_id, body=body,
                  reply_to_id=original.id if original is not None and original.deleted_at is None else None)
    db.session.add(msg)
    db.session.flush()
    mark_read(user, peer_id, msg.id)                  # your own message is read
    return msg


def mark_read(user, peer_id, last_id):
    if not last_id:
        return
    row = (for_business(MessageRead, user.business_id)
           .filter(MessageRead.user_id == user.id, MessageRead.peer_id == peer_id).first())
    if row is None:
        db.session.add(MessageRead(business_id=user.business_id, user_id=user.id, peer_id=peer_id, last_id=last_id))
    elif last_id > row.last_id:
        row.last_id = last_id


def unread_query(user):
    """Messages to this person (or to everyone) from someone else, newer than what they read there."""
    peer = case((Message.recipient_id.is_(None), EVERYONE), else_=Message.sender_id)
    seen = (db.session.query(MessageRead.last_id)
            .filter(MessageRead.user_id == user.id, MessageRead.peer_id == peer)
            .correlate(Message).scalar_subquery())
    return (db.session.query(func.count(Message.id))
            .filter(Message.business_id == user.business_id,
                    or_(Message.sender_id.is_(None), Message.sender_id != user.id),
                    or_(Message.recipient_id == user.id, Message.recipient_id.is_(None)),
                    Message.deleted_at.is_(None),
                    Message.id > func.coalesce(seen, 0)))


def unread_count(user):
    return unread_query(user).scalar() or 0


def conversations(user):
    """The conversation list: Everyone first, then people with messages (newest first), then the others.
    [{peer, name, user, last (Message or None), unread}] — 3 database questions whatever the number of people."""
    others = people(user)
    # the newest message of each conversation
    peer = case((Message.recipient_id.is_(None), EVERYONE),
                (Message.sender_id == user.id, Message.recipient_id), else_=Message.sender_id)
    mine = for_business(Message, user.business_id).filter(
        or_(Message.recipient_id.is_(None), Message.recipient_id == user.id, Message.sender_id == user.id))
    newest_ids = [i for (i,) in mine.with_entities(func.max(Message.id)).group_by(peer)]
    newest = {}
    if newest_ids:
        for m in for_business(Message, user.business_id).filter(Message.id.in_(newest_ids)):
            key = EVERYONE if m.recipient_id is None else (m.recipient_id if m.sender_id == user.id else m.sender_id)
            newest[key] = m
    # unread per conversation
    seen = (db.session.query(MessageRead.last_id)
            .filter(MessageRead.user_id == user.id, MessageRead.peer_id == peer).correlate(Message).scalar_subquery())
    unread = dict(db.session.query(peer, func.count(Message.id))
                  .filter(Message.business_id == user.business_id,
                          or_(Message.sender_id.is_(None), Message.sender_id != user.id),
                          or_(Message.recipient_id == user.id, Message.recipient_id.is_(None)),
                          Message.deleted_at.is_(None),
                          Message.id > func.coalesce(seen, 0))
                  .group_by(peer).all())
    bid = user.business_id
    rows = [{"peer": EVERYONE, "code": peer_code(bid, EVERYONE), "name": "Everyone", "user": None,
             "last": newest.get(EVERYONE), "unread": unread.get(EVERYONE, 0)}]
    talked, quiet = [], []
    for u in others:
        row = {"peer": u.id, "code": peer_code(bid, u.id), "name": u.full_name, "user": u, "last": newest.get(u.id), "unread": unread.get(u.id, 0)}
        (talked if row["last"] else quiet).append(row)
    talked.sort(key=lambda r: r["last"].id, reverse=True)
    return rows + talked + quiet


def readers(user, peer_id):
    """Who has read how far in this conversation, for the "Seen" ticks on my messages: [(first name, last id seen)].
    One person: just them. Everyone: each other person of the business who opened it."""
    q = (db.session.query(User.full_name, MessageRead.last_id).join(User, User.id == MessageRead.user_id)
         .filter(MessageRead.business_id == user.business_id, MessageRead.user_id != user.id))
    if peer_id == EVERYONE:
        q = q.filter(MessageRead.peer_id == EVERYONE)
    else:
        q = q.filter(MessageRead.user_id == peer_id, MessageRead.peer_id == user.id)
    return [((name or "").split(" ")[0], last) for name, last in q.all()]


def find_in_thread(user, peer_id, message_id):
    """A message of this conversation (or None)."""
    try:
        message_id = int(message_id)
    except (TypeError, ValueError):
        return None
    return _thread(user, peer_id).filter(Message.id == message_id).first()


def delete_message(user, msg, admin):
    """Delete a message: the sender within DELETE_MINUTES, an administrator any time. Its text is wiped;
    everyone sees "This message was deleted" in its place. Raises MessageError if it can't be deleted."""
    from datetime import datetime, timezone

    from app.models.business.message import DELETE_MINUTES

    if msg.delete_until(user, admin) is None:
        if msg.deleted_at is not None:
            raise MessageError("This message was already deleted.")
        raise MessageError(f"A message can only be deleted in the first {DELETE_MINUTES} minutes after sending it.")
    msg.deleted_at = datetime.now(timezone.utc)
    msg.deleted_by_admin = bool(admin and msg.sender_id != user.id)
    msg.body = ""


def deleted_since(user, peer_id, first_id):
    """Ids of the conversation's messages from `first_id` on that are deleted (the open page swaps them)."""
    if not first_id:
        return []
    return [i for (i,) in _thread(user, peer_id).filter(Message.id >= first_id, Message.deleted_at.isnot(None))
            .with_entities(Message.id).all()]
