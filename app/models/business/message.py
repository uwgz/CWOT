"""Messages to one person or to everyone in the business. Unread counts come with each page; an open conversation
checks every 25 seconds. MessageRead: the last message id each person saw per conversation (peer_id 0 = Everyone)."""
from app.extensions import db
from app.models.mixins import TenantMixin, utcnow

EVERYONE = 0
# the business's chat colours (administrators); bubble colours dark enough for white text
CHAT_MINE = ["#2563eb", "#0ea5e9", "#0d9488", "#16a34a", "#4f46e5", "#7c3aed", "#db2777", "#e11d48",
             "#475569", "#111827"]
# The others' bubbles and the background: soft colours, each with its own shade for night mode: (day, night)
CHAT_THEIRS = {"sand": ("#fef3c7", "#3b3322"), "mint": ("#dcfce7", "#1d3527"), "sky": ("#e0f2fe", "#1a3242"),
               "lavender": ("#ede9fe", "#2d2746"), "rose": ("#ffe4e6", "#3e2329"), "slate": ("#e2e8f0", "#2c3342")}
CHAT_BG = {"sand": ("#fdf6e3", "#1e1b15"), "mint": ("#ecfdf5", "#131d18"), "sky": ("#f0f9ff", "#121b22"),
           "lavender": ("#f5f3ff", "#18161f"), "rose": ("#fff1f2", "#201517"), "slate": ("#f1f5f9", "#14171d")}


def chat_style(business):
    """The CSS variables for the conversation (empty = the app's own colours)."""
    out = []
    if business.chat_mine in CHAT_MINE:
        out.append(f"--my-bubble:{business.chat_mine}")
    if business.chat_theirs in CHAT_THEIRS:
        day, night = CHAT_THEIRS[business.chat_theirs]
        out += [f"--their-day:{day}", f"--their-night:{night}"]
    if business.chat_bg in CHAT_BG:
        day, night = CHAT_BG[business.chat_bg]
        out += [f"--bg-day:{day}", f"--bg-night:{night}"]
    return ";".join(out)
MESSAGE_MAX = 2000
DELETE_MINUTES = 30            # the sender can delete a message this long after sending it; administrators any time


class Message(TenantMixin, db.Model):
    __tablename__ = "messages"
    __table_args__ = (db.Index("ix_messages_business_recipient", "business_id", "recipient_id", "id"),)

    id = db.Column(db.Integer, primary_key=True)
    sender_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"), index=True)
    sender_name = db.Column(db.String(120), nullable=False)       # kept if the account is removed
    recipient_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), index=True)   # None = everyone
    body = db.Column(db.Text, nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False, index=True)

    reply_to_id = db.Column(db.Integer, db.ForeignKey("messages.id", ondelete="SET NULL"))   # a reply: to which one
    deleted_at = db.Column(db.DateTime(timezone=True))             # deleted: shown as "This message was deleted"
    deleted_by_admin = db.Column(db.Boolean)                       # … by an administrator (not the sender)

    sender = db.relationship("User", foreign_keys=[sender_id])
    reply_to = db.relationship("Message", remote_side=[id], foreign_keys=[reply_to_id])

    def delete_until(self, user, admin):
        """Can `user` delete this message? None: no. 0: yes, any time (an administrator).
        Otherwise: until when (milliseconds since 1970, for the page to take the bin away on time)."""
        from datetime import datetime, timedelta, timezone

        from app.models.mixins import as_utc

        if self.deleted_at is not None:
            return None
        if admin:
            return 0
        if self.sender_id != user.id:
            return None
        until = as_utc(self.created_at) + timedelta(minutes=DELETE_MINUTES)
        return int(until.timestamp() * 1000) if until > datetime.now(timezone.utc) else None

class MessageRead(TenantMixin, db.Model):
    """The last message a person has seen in one conversation."""
    __tablename__ = "message_reads"
    __table_args__ = (db.UniqueConstraint("user_id", "peer_id", name="uq_message_reads_user_peer"),)

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    peer_id = db.Column(db.Integer, nullable=False, default=EVERYONE)     # 0 = everyone, else the other person
    last_id = db.Column(db.Integer, nullable=False, default=0)
