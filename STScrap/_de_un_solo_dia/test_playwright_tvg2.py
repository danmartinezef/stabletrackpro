"""
Captura TODAS las requests JSON de TVG para encontrar el endpoint de resultados
"""
import asyncio, json, re
from playwright.async_api import async_playwright

TARGET_DATE = "2026-06-19"
TARGET_TRACK = "LRL"

async def main():
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        context = await browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                       "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
        )
        page = await context.new_page()

        api_calls = []

        async def on_response(response):
            url = response.url
            ct = response.headers.get("content-type", "")
            # Capturar todo JSON (no importa la URL)
            if "json" in ct:
                try:
                    body = await response.text()
                    if len(body) > 20:
                        api_calls.append({"url": url, "status": response.status, "body": body})
                        print(f"[JSON] {response.status} {url[:100]}")
                except:
                    pass

        page.on("response", on_response)

        url = f"https://www.tvg.com/racetracks/{TARGET_TRACK}/results?activeDate={TARGET_DATE}"
        print(f"Cargando {url}...")
        try:
            await page.goto(url, wait_until="networkidle", timeout=40000)
        except Exception as e:
            print(f"Timeout: {e}")

        await asyncio.sleep(8)

        print(f"\nTotal JSON calls: {len(api_calls)}")

        # Buscar calls que contengan datos de carreras
        for c in api_calls:
            body = c["body"]
            if any(k in body for k in ["winner", "winPayout", "result", "Finalized", "payoff"]):
                print(f"\n{'='*60}")
                print(f"URL: {c['url']}")
                try:
                    data = json.loads(body)
                    print(json.dumps(data, indent=2)[:2000])
                except:
                    print(body[:1000])

        # Mostrar las primeras 10 URLs encontradas
        print(f"\nPrimeras 10 URLs JSON:")
        for c in api_calls[:10]:
            print(f"  {c['status']} {c['url'][:100]}")

        # Intentar obtener texto de la página con resultados
        try:
            # Buscar elemento de resultado de carrera
            await page.wait_for_selector(".race-result, .result-card, [data-race-result]", timeout=5000)
            txt = await page.inner_text(".race-result, .result-card")
            print(f"\nTexto resultado: {txt[:500]}")
        except:
            pass

        await browser.close()

asyncio.run(main())
