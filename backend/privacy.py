"""Privacy: mask personal data, the privacy notice (EN + BM), consent records, and the "please verify" reply.

Ideas taken from the CR3 Case 1 reference folder:
  * stronger masking patterns (passport and long numbers too, e-mail first)
  * a full notice with the contents PDPA s.7 asks for, contact details from .env
  * a tick box "I am 18 or older" (Regulations 2013, reg 3(3))
  * the notice version is a fingerprint of the exact wording, and the wording is saved (reg 3: prove what was agreed)

The notice text is a template for this class project. A real business must have its notice checked by its
Data Protection Officer or a lawyer.
"""
import hashlib
import os

from backend import redaction
from backend.db import sql

# ---------- Masking: take identifiers out of typed text before it leaves this computer (backend/redaction.py) ----------

PII_PATTERNS = redaction.PATTERNS   # e-mail, IC, card, phone, passport and long numbers (backend/redaction.py)


# "my IC 900101-14-5678, I am Mei Ling" -> "my IC [IC number], I am [name]". Also hides addresses.
# known: names to hide wherever they appear (for example the customer's own name).
def mask_pii(text: str | None, known=()) -> str:
    return redaction.redact(text or "", known)


# Langfuse(mask=...) hook: mask every string in a trace
def mask_for_langfuse(data, **kwargs):
    if isinstance(data, str):
        return mask_pii(data)
    if isinstance(data, dict):
        return {key: mask_for_langfuse(value) for key, value in data.items()}
    if isinstance(data, list):
        return [mask_for_langfuse(item) for item in data]
    return data


# ---------- The privacy notice (PDPA s.7: written, in Bahasa Malaysia and English, before collection) ----------

def settings() -> dict:
    """Details shown in the notice. Set them in .env; the defaults are only for the class demo."""
    return {
        "company": (os.environ.get("COMPANY_NAME") or "Riverside Gadgets"),
        "contact_role": (os.environ.get("PRIVACY_CONTACT_ROLE") or "Data Protection Officer"),
        "contact_email": (os.environ.get("PRIVACY_CONTACT_EMAIL") or "privacy@riverside.example"),
        "contact_phone": (os.environ.get("PRIVACY_CONTACT_PHONE") or "(not set)"),
        "ai_recipient": (os.environ.get("AI_RECIPIENT") or "OpenAI (United States)"),
        "log_days": (os.environ.get("LOG_RETENTION_DAYS") or "90"),
    }


NOTICE = {
    "en": """**Privacy Notice: Riverside Gadgets Customer Support Account ({company})**

1. **Personal data we process.** Your full name, email address and password (stored only in encrypted, one-way hashed form); the messages you send to us; the order records we hold for your email address; and a security log of activity on your account.
2. **Purpose.** To verify that orders belong to you, respond to your support requests, communicate with you by email, and protect your account against unauthorised use.
3. **Source.** Information you provide to us, and the order records created when you purchase from us.
4. **Obligatory or voluntary.** Your name, email address and a password are required to create an account. If you prefer not to provide them, you may still contact us at {contact_email}.
5. **Disclosure to third parties.** Google (Gmail) delivers our emails. Only if you choose to enable AI assistance, your messages (with IC, card, phone and email details removed) and relevant order details are shared with {ai_recipient} so that AI can help prepare responses and answer product enquiries. These providers may process data outside Malaysia.
6. **Your choices.** AI assistance is optional; without it, our support team will respond to you by email. You may enable or disable AI assistance, or delete your account, at any time under "Privacy & Consent". Please do not share other people's personal details or your own sensitive information.
7. **Retention.** Your account and support requests are kept until you delete your account. Security and consent records are kept for {log_days} days. Links and codes in our emails expire after 30 minutes.
8. **Your rights.** You may request access to your personal data (using "Download my data"), request corrections, or withdraw your consent by deleting your account. You may also lodge a complaint with the Personal Data Protection Commissioner.
9. **Contact us.** {contact_role}. Email: {contact_email}. Phone: {contact_phone}.""",

    "ms": """**Notis privasi: akaun sokongan Riverside Gadgets anda ({company})**

1. **Data yang diproses.** Nama, alamat e-mel dan kata laluan anda (disimpan hanya sebagai cincang sehala); mesej yang anda hantar; rekod pesanan sedia ada bagi alamat e-mel anda; dan log keselamatan aktiviti akaun.
2. **Tujuan.** Untuk mengesahkan pesanan itu milik anda, menjawab permintaan sokongan, membalas melalui e-mel, dan melindungi akaun anda daripada penyalahgunaan.
3. **Sumber.** Daripada anda, dan daripada rekod pesanan yang diwujudkan semasa anda membuat pesanan.
4. **Wajib atau sukarela.** Nama, e-mel dan kata laluan diperlukan untuk membuat akaun. Tanpanya anda masih boleh menghubungi kami di {contact_email}.
5. **Penerima data.** Google (Gmail) menghantar e-mel kami. Hanya jika anda menghidupkan AI: mesej anda, selepas nombor kad pengenalan, kad bank, telefon dan e-mel dibuang, serta butiran pesanan dihantar kepada {ai_recipient} supaya AI dapat menyediakan jawapan dan menjawab soalan produk. Pembekal ini mungkin memproses data di luar Malaysia.
6. **Pilihan anda.** AI adalah pilihan. Tanpanya, kakitangan kami menjawab permintaan anda melalui e-mel. Anda boleh menghidupkan atau mematikan AI, dan memadam akaun anda, pada bila-bila masa di "Privacy & Consent". Jangan taip butiran orang lain atau butiran sensitif anda.
7. **Tempoh simpanan.** Akaun dan mesej anda: sehingga anda memadam akaun. Rekod keselamatan dan persetujuan: {log_days} hari. Pautan dalam e-mel kami tamat selepas 30 minit.
8. **Hak anda.** Anda boleh meminta akses kepada data anda (guna "Download my data"), meminta pembetulan, atau menarik balik persetujuan dengan memadam akaun. Anda juga boleh membuat aduan kepada Pesuruhjaya Perlindungan Data Peribadi.
9. **Hubungi kami.** {contact_role}. E-mel: {contact_email}. Telefon: {contact_phone}.""",
}

# The words next to the tick box (reg 3(3): under 18 needs a parent or guardian)
CONSENT = {
    "en": "I confirm that I am 18 years of age or older, that I have read the privacy notice, and that I consent to the processing of my personal data as described.",
    "ms": "Saya mengesahkan bahawa saya berumur 18 tahun ke atas, telah membaca notis privasi, dan bersetuju dengan pemprosesan data peribadi saya seperti yang dinyatakan.",
}


# The words next to the separate, optional AI tick box (PDPA s.129(3)(a): consent for data going abroad)
AI_CONSENT = {
    "en": "Optional: I consent to my messages (with personal identifiers removed) and order details being shared "
          "with {ai_recipient}, outside Malaysia, so that AI assistance can be used to respond to me.",
    "ms": "Pilihan: Saya bersetuju mesej saya (selepas pengecam peribadi dibuang) dan butiran pesanan saya dikongsi "
          "dengan {ai_recipient}, di luar Malaysia, supaya bantuan AI dapat digunakan untuk menjawab saya.",
}


def notice(language: str) -> str:
    return NOTICE[language].format_map(settings())


def consent_wording() -> str:
    return CONSENT["en"] + " / " + CONSENT["ms"]


def ai_consent_wording() -> str:
    return (AI_CONSENT["en"] + " / " + AI_CONSENT["ms"]).format_map(settings())


# The exact wording shown today, in both languages, and its version (a fingerprint of that wording)
def current_notice() -> tuple[str, str]:
    body = (notice("en") + "\n\n" + notice("ms") + "\n\nTick box: " + consent_wording()
            + "\n\nAI tick box: " + ai_consent_wording())
    return hashlib.sha256(body.encode()).hexdigest()[:16], body


# Save the wording once per version, and return the version to put in the consent record
def save_notice() -> str:
    version, body = current_notice()
    sql("INSERT INTO notice_table (version, body) VALUES (%s, %s) ON CONFLICT (version) DO NOTHING", (version, body))
    return version


# ---------- AI consent: separate from the account, can be turned on and off (PDPA s.38) ----------

# Is the AI on for this account? Only if the newest AI choice is "on" AND it was given for today's notice wording.
def ai_consent(account_id: int) -> bool:
    rows = sql(
        """
        SELECT purpose, notice_version FROM consent_table
        WHERE thread_id = %s AND purpose IN ('ai_chat', 'ai_chat_withdrawn')
        ORDER BY consent_id DESC LIMIT 1
        """,
        (f"account-{account_id}",)
    )
    return bool(rows) and rows[0]["purpose"] == "ai_chat" and rows[0]["notice_version"] == current_notice()[0]


# Turn the AI on or off. A new row is added each time, so the history can be proven later.
def set_ai_consent(account_id: int, email: str, on: bool) -> None:
    from backend.db import log_consent
    log_consent(f"account-{account_id}", email, save_notice(), "ai_chat" if on else "ai_chat_withdrawn")


# When the customer agreed to the privacy notice, and their AI choices, newest first
def consent_history(account_id: int) -> list[dict]:
    return sql(
        """
        SELECT purpose, notice_version, created_at FROM consent_table
        WHERE thread_id = %s ORDER BY consent_id DESC
        """,
        (f"account-{account_id}",)
    )


# ---------- Reply when a customer cannot be confirmed (same wording for every failed check) ----------
# The same text whether the order does not exist or belongs to someone else, so nothing is given away.

def ask_for_details(name: str | None = None, reference: str | None = None) -> str:
    first_name = (name or "").split()[0] if (name or "").strip() else "Customer"
    app_url = os.environ.get("APP_URL") or "http://localhost:8501"
    ref_line = f" (reference {reference})" if reference else ""
    return (
        f"Dear {first_name},\n\n"
        f"Thank you for contacting Riverside Gadgets. We have received your support request{ref_line} "
        "and would be glad to help.\n\n"
        "To protect your privacy, we only share order information once we can match the order to the email "
        "address on your account. We were unable to do so from your message, so we need one more detail "
        "from you.\n\n"
        "What to do next:\n"
        f"1. Sign in to your account at {app_url}\n"
        "2. Find your order number (for example, RG-1003) under the My Orders tab or in your order "
        "confirmation email.\n"
        "3. Send us a new message from the Support tab and include that order number.\n\n"
        "If you placed the order using a different email address, please let us know in your message and "
        "our team will assist you.\n\n"
        "For your security, please do not send your IC number, card details or password. "
        "Riverside Gadgets will never ask for this information.\n\n"
        "Kind regards,\n"
        "Riverside Gadgets Customer Support"
    )


if __name__ == "__main__":
    print(mask_pii("IC 900101-14-5678, card 4111 1111 1111 1111, phone 012-345 6789, a@b.com, A12345678, RG-1003, RM749"))
