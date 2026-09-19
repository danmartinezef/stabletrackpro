"""
Usa Playwright para:
1. Abrir TVG results page en browser headless real
2. Interceptar llamadas XHR/fetch para descubrir el API endpoint
3. Mostrar los datos de resultados capturados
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
            viewport={"width": 1280, "height": 800},
        )
        page = await context.new_page()

        api_calls = []

        # Interceptar todas las requests XHR/fetch
        async def on_response(response):
            url = response.url
            ct = response.headers.get("content-type", "")
            if "json" in ct and ("race" in url.lower() or "result" in url.lower()):
                try:
                    body = await response.text()
                    api_calls.append({"url": url, "body": body[:2000]})
                    print(f"[API] {response.status} {url[:100]}")
                except:
                    pass

        page.on("response", on_response)

        print(f"Navegando a TVG resultados para {TARGET_TRACK}...")
        url = f"https://www.tvg.com/racetracks/{TARGET_TRACK}/results?activeDate={TARGET_DATE}"
        try:
            await page.goto(url, wait_until="networkidle", timeout=30000)
        except Exception as e:
            print(f"Timeout/error: {e}")

        await asyncio.sleep(5)  # Esperar carga adicional

        # Mostrar los API calls capturados
        print(f"\n{'='*60}")
        print(f"API calls capturados: {len(api_calls)}")
        for c in api_calls:
            print(f"\n--- URL: {c['url']}")
            try:
                data = json.loads(c["body"])
                print(json.dumps(data, indent=2)[:1000])
            except:
                print(c["body"][:500])

        # Si no capturó nada, mostrar el HTML de la pagina
        if not api_calls:
            print("\nNo se capturaron API calls con resultados.")
            content = await page.content()
            # Buscar datos embebidos
            m = re.search(r'"raceNumber"\s*:\s*3.*?"winner"', content, re.DOTALL)
            if m:
                print("DATOS RACE 3 EN HTML:", m.group(0)[:300])
            else:
                print("Título de página:", await page.title())

        await browser.close()

asyncio.run(main())
