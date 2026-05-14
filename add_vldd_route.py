from pathlib import Path

path = Path("main.py")
text = path.read_text()

route = '''
@app.get("/vldd", response_class=HTMLResponse)
async def get_vldd_html():
    cur_dir = os.path.dirname(os.path.abspath(__file__))
    vldd_path = os.path.join(cur_dir, "vldd.html")
    if not os.path.exists(vldd_path):
        return HTMLResponse(content="<h1>Error: vldd.html not found on server</h1>", status_code=404)
    with open(vldd_path, "r", encoding="utf-8") as f:
        content = f.read()
    return HTMLResponse(
        content=content,
        headers={
            "Cache-Control": "no-cache, no-store, must-revalidate",
            "Pragma": "no-cache",
            "Expires": "0",
        },
    )

'''

if '@app.get("/vldd"' not in text:
    text = text.replace("class BoqBulkRequest", route + "class BoqBulkRequest", 1)
    path.write_text(text)

print("vldd route ready")
