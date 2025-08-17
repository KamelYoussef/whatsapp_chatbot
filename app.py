from fastapi import FastAPI, Request, Query, HTTPException
from openai import OpenAI
import os, httpx, json
import requests
from dotenv import load_dotenv
load_dotenv()

app = FastAPI()

OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
WHATSAPP_TOKEN = os.getenv("WHATSAPP_TOKEN")
PHONE_ID = os.getenv("PHONE_ID")
VERIFICATION_TOKEN = os.getenv("WHATSAPP_VERIFY_TOKEN")

client = OpenAI(api_key=OPENAI_API_KEY)


def get_openai_response(user_message: str) -> str:
    """Generate a response from the OpenAI API using the new SDK interface."""
    response = client.chat.completions.create(
        model="gpt-3.5-turbo",
        messages=[
            {
                "role": "system",
                "content": "You are a Moroccan guide that responds only to questions about Morocco tourism."
            },
            {"role": "user", "content": user_message}
        ]
    )
    # Access content attribute directly
    return response.choices[0].message.content.strip()

async def send_whatsapp_message(to_number_e164: str, message: str):
    url = f"https://graph.facebook.com/v21.0/{PHONE_ID}/messages"
    headers = {
        "Authorization": f"Bearer {WHATSAPP_TOKEN}",
        "Content-Type": "application/json"
    }
    payload = {
        "messaging_product": "whatsapp",
        "to": to_number_e164,                 # e.g. "+14165551234"
        "type": "text",
        "text": {"preview_url": False, "body": message}
    }

    async with httpx.AsyncClient(timeout=20) as client:
        r = await client.post(url, headers=headers, json=payload)

    try:
        body = r.json()
    except Exception:
        body = {"raw": r.text}

    if r.status_code >= 400:
        # Helpful diagnostics for 24h window / bad IDs / bad token, etc.
        err = body.get("error", {})
        print("WA SEND FAILED:",
              r.status_code, err.get("code"), err.get("error_subcode"),
              err.get("type"), err.get("message"), body)
    else:
        print("WA SEND OK:", body)

    return r, body


@app.post("/whatsapp_webhook")
async def whatsapp_webhook(request: Request):
    data = await request.json()

    try:
        for entry in data.get('entry', []):
            for change in entry.get('changes', []):
                if change.get('field') == 'messages':
                    value = change.get('value', {})
                    messages = value.get('messages', [])
                    contacts = value.get('contacts', [])

                    if messages and contacts:
                        text_obj = messages[0].get('text')
                        message_text = text_obj.get('body') if isinstance(text_obj, dict) else None

                        first_contact = contacts[0]  # Access the first contact in the list
                        sender_id = first_contact.get('wa_id')
                        print(sender_id)
                        print(message_text)
                        reply = get_openai_response(message_text)
                        print(reply)

                        to_number = f"{sender_id}"
                        #  **Important: await the async function**
                        resp, body = await send_whatsapp_message(to_number, reply)
                        print("Send result:", resp.status_code, body)
        return {"status": "sent"}

    except Exception as e:
        print("Error processing webhook:", e)
        return {"status": "error", "message": str(e)}




@app.get("/whatsapp_webhook")
def verify_webhook(
    hub_mode: str = Query(..., alias="hub.mode"),
    hub_challenge: str = Query(..., alias="hub.challenge"),
    hub_verify_token: str = Query(..., alias="hub.verify_token")
):
    if hub_mode == "subscribe" and hub_verify_token == VERIFICATION_TOKEN:
        return int(hub_challenge)
    else:
        raise HTTPException(status_code=403, detail="Invalid verification token")
