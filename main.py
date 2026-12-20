from fastapi import FastAPI, Request, Form, HTTPException
import csv
import io
from fastapi.responses import RedirectResponse, StreamingResponse
from fastapi.templating import Jinja2Templates
from supabase import create_client, Client
from datetime import datetime

app = FastAPI()

# Supabase Credentials (Apna yahan daal dena)
SUPABASE_URL = "https://ozstskgokzppbfbbubyp.supabase.co"
SUPABASE_KEY = "sb_publishable_JDP0BufPA7MpgLSi8wffMg_i7_64gVO"

supabase: Client = create_client(SUPABASE_URL, SUPABASE_KEY)

templates = Jinja2Templates(directory="templates")

@app.get("/")
async def read_root(
    request: Request,
    q: str = "",
    tx_type: str = "all",
    year: str = "",
):
    # Supabase se transactions fetch karo
    try:
        response = supabase.table("transactions").select("*").order("date", desc=True).execute()
        all_transactions = response.data or []
    except Exception as e:
        all_transactions = []

# Available years + Year-wise summary (no person/note breakdown)
    yearly_map = {}
    for t in all_transactions:
        tx_date = str(t.get("date") or "")
        if len(tx_date) < 4:
            continue
        yr = tx_date[:4]
        amt = float(t.get("amount") or 0)

        if yr not in yearly_map:
            yearly_map[yr] = {"year": yr, "gives": 0.0, "takes": 0.0, "count": 0}

        if amt >= 0:
            yearly_map[yr]["gives"] += abs(amt)
        else:
            yearly_map[yr]["takes"] += abs(amt)
        yearly_map[yr]["count"] += 1

    available_years = sorted(yearly_map.keys(), reverse=True)
    yearly_summary = []
    for yr in available_years:
        entry = yearly_map[yr]
        entry["balance"] = entry["takes"] - entry["gives"]
        yearly_summary.append(entry)

    # Search + Type + Year filter apply karo
    q_clean = q.strip().lower()
    transactions = []
    for t in all_transactions:
        amount = float(t.get("amount") or 0)
        reason = str(t.get("reason") or "").lower()
        tx_date = str(t.get("date") or "")

        if q_clean and q_clean not in reason and q_clean not in tx_date.lower():
            continue
        if tx_type == "give" and amount < 0:
            continue
        if tx_type == "take" and amount >= 0:
            continue
        if year and not tx_date.startswith(year):
            continue

        transactions.append(t)

    # Filtered list ke hisab se totals calculate karo
    total_gives = sum(abs(float(t["amount"])) for t in transactions if float(t["amount"]) >= 0)
    total_takes = sum(abs(float(t["amount"])) for t in transactions if float(t["amount"]) < 0)
    total_balance = total_takes - total_gives

    return templates.TemplateResponse(
        request=request,
        name="index.html",
        context={
            "transactions": transactions,
            "total_gives": total_gives,
            "total_takes": total_takes,
            "total_balance": total_balance,
            "q": q,
            "tx_type": tx_type,
            "year": year,
            "available_years": available_years,
            "yearly_summary": yearly_summary,
        },
    )
@app.post("/add")
async def add_transaction(
    date: str = Form(...),
    amount: float = Form(...),
    reason: str = Form(...)
):
    payload = {
        "date": date,
        "amount": amount,
        "reason": reason,
        "screenshot": ""
    }
    supabase.table("transactions").insert(payload).execute()
    return RedirectResponse(url="/", status_code=303)

@app.post("/delete/{item_id}")
async def delete_transaction(item_id: str):
    supabase.table("transactions").delete().eq("id", item_id).execute()
    return RedirectResponse(url="/", status_code=303)

@app.get("/edit/{item_id}")
async def edit_transaction_page(request: Request, item_id: str):
    response = supabase.table("transactions").select("*").eq("id", item_id).limit(1).execute()
    rows = response.data or []
    if not rows:
        raise HTTPException(status_code=404, detail="Transaction not found")

    return templates.TemplateResponse(
        request=request,
        name="edit.html",
        context={"transaction": rows[0]},
    )

@app.post("/edit/{item_id}")
async def update_transaction(
    item_id: str,
    date: str = Form(...),
    amount: float = Form(...),
    reason: str = Form(...)
):
    payload = {
        "date": date,
        "amount": amount,
        "reason": reason,
    }
    response = supabase.table("transactions").update(payload).eq("id", item_id).execute()
    if not response.data:
        raise HTTPException(status_code=404, detail="Transaction not found")

    return RedirectResponse(url="/", status_code=303)

@app.get("/export.csv")
async def export_csv(
    q: str = "",
    tx_type: str = "all",
    year: str = "",
):
    try:
        response = supabase.table("transactions").select("*").order("date", desc=True).execute()
        all_transactions = response.data or []
    except Exception:
        all_transactions = []

    q_clean = q.strip().lower()
    rows = []
    for t in all_transactions:
        amount = float(t.get("amount") or 0)
        reason = str(t.get("reason") or "")
        tx_date = str(t.get("date") or "")

        if q_clean and q_clean not in reason.lower() and q_clean not in tx_date.lower():
            continue
        if tx_type == "give" and amount < 0:
            continue
        if tx_type == "take" and amount >= 0:
            continue
        if year and not tx_date.startswith(year):
            continue

        rows.append(t)

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["id", "date", "type", "amount", "reason"])

    for t in rows:
        amt = float(t.get("amount") or 0)
        tx_label = "give" if amt >= 0 else "take"
        writer.writerow([
            t.get("id", ""),
            t.get("date", ""),
            tx_label,
            amt,
            t.get("reason", ""),
        ])

    output.seek(0)
    filename = f"transactions_{year or 'all'}.csv"
    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
