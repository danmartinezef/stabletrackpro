"""
Navega a la página de resultados pasados de TVG para LRL Race 3
y captura el query GraphQL con los pagos reales.
"""
import asyncio, json
from playwright.async_api import async_playwright

async def main():
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        context = await browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                       "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
        )
        page = await context.new_page()

        result_queries = []

        async def on_request(request):
            if "graphql" in request.url:
                body = request.post_data or ""
                result_queries.append({"url": request.url, "body": body})

        async def on_response(response):
            if "graphql" in response.url:
                try:
                    body = await response.text()
                    data = json.loads(body)
                    s = json.dumps(data)
                    # Buscar pagos / resultados
                    if any(k in s for k in ["payout", "Payout", "winner", "Winner", "finishPosition", "biNumber"]):
                        idx = len(result_queries) - 1
                        q_body = result_queries[idx]["body"] if idx >= 0 else ""
                        print(f"\n{'='*60}")
                        print(f"QUERY:\n{q_body[:800]}")
                        print(f"\nRESPONSE:\n{s[:2000]}")
                except:
                    pass

        page.on("request", on_request)
        page.on("response", on_response)

        # Navegar a past results de TVG para LRL
        urls_to_try = [
            "https://www.tvg.com/past-performances/LRL/2026-06-19/3",
            "https://www.tvg.com/results/LRL/2026-06-19/3",
            "https://www.tvg.com/racetracks/LRL/results/3?activeDate=2026-06-19",
        ]

        for url in urls_to_try:
            print(f"\nIntentando: {url}")
            try:
                await page.goto(url, wait_until="networkidle", timeout=20000)
                await asyncio.sleep(5)
                title = await page.title()
                print(f"Título: {title}")
            except Exception as e:
                print(f"Error: {e}")

        await browser.close()
        print(f"\nTotal queries capturados: {len(result_queries)}")

asyncio.run(main())
