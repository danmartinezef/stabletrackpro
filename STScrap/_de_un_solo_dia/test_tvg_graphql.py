"""
Captura los queries GraphQL de TVG para resultados de carreras
"""
import asyncio, json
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

        graphql_calls = []

        async def on_request(request):
            if "graphql" in request.url:
                try:
                    body = request.post_data
                    if body:
                        graphql_calls.append({"url": request.url, "body": body})
                except:
                    pass

        async def on_response(response):
            if "graphql" in response.url:
                try:
                    body = await response.text()
                    data = json.loads(body)
                    # Buscar datos de carrera LRL
                    body_str = json.dumps(data)
                    if "LRL" in body_str or "Laurel" in body_str:
                        print(f"\n[GRAPHQL con LRL] {response.url}")
                        # Buscar en graphql_calls el request correspondiente
                        if graphql_calls:
                            print(f"QUERY: {graphql_calls[-1]['body'][:500]}")
                        print(f"RESPONSE: {body_str[:1000]}")
                    elif "winner" in body_str.lower() or "Finalized" in body_str:
                        print(f"\n[GRAPHQL con winner/Finalized]")
                        if graphql_calls:
                            print(f"QUERY: {graphql_calls[-1]['body'][:500]}")
                        print(f"RESPONSE: {body_str[:500]}")
                except:
                    pass

        page.on("request", on_request)
        page.on("response", on_response)

        # Navegar a la pagina de resultados de LRL
        url = f"https://www.tvg.com/racetracks/{TARGET_TRACK}/results?activeDate={TARGET_DATE}"
        print(f"Cargando {url}...")
        try:
            await page.goto(url, wait_until="networkidle", timeout=40000)
        except Exception as e:
            print(f"Timeout: {e}")

        await asyncio.sleep(10)

        # Mostrar TODOS los queries GraphQL capturados
        print(f"\n{'='*60}")
        print(f"Total GraphQL requests: {len(graphql_calls)}")
        for i, call in enumerate(graphql_calls):
            try:
                body = json.loads(call["body"])
                op = body.get("operationName", "?")
                print(f"\n[{i+1}] op={op}")
                if "result" in op.lower() or "race" in op.lower() or "track" in op.lower():
                    print(f"  QUERY COMPLETO:")
                    print(call["body"][:1000])
            except:
                print(f"\n[{i+1}] {call['body'][:200]}")

asyncio.run(main())
