import asyncio
import logging
import os
from datetime import datetime

import gspread
from aiogram import Bot, Dispatcher
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import Message
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from dotenv import load_dotenv
from oauth2client.service_account import ServiceAccountCredentials

load_dotenv()

BOT_TOKEN = os.getenv("BOT_TOKEN")
GROUP_ID = os.getenv("GROUP_ID")

logging.basicConfig(level=logging.INFO)

bot = Bot(token=BOT_TOKEN)
storage = MemoryStorage()
dp = Dispatcher(storage=storage)

scope = [
    "https://spreadsheets.google.com/feeds",
    "https://www.googleapis.com/auth/drive"
]

creds = ServiceAccountCredentials.from_json_keyfile_name(
    "credentials.json",
    scope
)

client = gspread.authorize(creds)
sheet = client.open("Products").sheet1

product_cache = []

class ProductForm(StatesGroup):
    image = State()
    name = State()
    barcode = State()
    weight = State()
    expiry = State()
    quantity = State()

class SearchForm(StatesGroup):
    query = State()

def get_products():
    rows = sheet.get_all_values()[1:]
    return rows

@dp.message(Command("start"))
async def start(message: Message):
    await message.answer(
        "✅ Expiry Alert Bot Ready\n\n"
        "/add = Add Product\n"
        "/show = Show Products\n"
        "/search = Search Product"
    )

@dp.message(Command("add"))
async def add_product(message: Message, state: FSMContext):
    await state.set_state(ProductForm.image)
    await message.answer("📸 Send Product Image")

@dp.message(ProductForm.image)
async def get_image(message: Message, state: FSMContext):

    if not message.photo:
        await message.answer("❌ Please send product image")
        return

    file_id = message.photo[-1].file_id

    await state.update_data(image=file_id)

    await state.set_state(ProductForm.name)

    await message.answer("📝 Send Product Name")

@dp.message(ProductForm.name)
async def get_name(message: Message, state: FSMContext):

    await state.update_data(name=message.text)

    await state.set_state(ProductForm.barcode)

    await message.answer("🏷 Send Barcode")

@dp.message(ProductForm.barcode)
async def get_barcode(message: Message, state: FSMContext):

    await state.update_data(barcode=message.text)

    await state.set_state(ProductForm.weight)

    await message.answer("⚖ Send Weight")

@dp.message(ProductForm.weight)
async def get_weight(message: Message, state: FSMContext):

    await state.update_data(weight=message.text)

    await state.set_state(ProductForm.expiry)

    await message.answer("📅 Send Expiry Date\nFormat: YYYY-MM-DD")

@dp.message(ProductForm.expiry)
async def get_expiry(message: Message, state: FSMContext):

    try:
        datetime.strptime(message.text, "%Y-%m-%d")
    except:
        await message.answer("❌ Invalid Date Format")
        return

    await state.update_data(expiry=message.text)

    await state.set_state(ProductForm.quantity)

    await message.answer("📦 Send Quantity")

@dp.message(ProductForm.quantity)
async def get_quantity(message: Message, state: FSMContext):

    await state.update_data(quantity=message.text)

    data = await state.get_data()

    sheet.append_row([
        data["image"],
        data["name"],
        data["barcode"],
        data["weight"],
        data["expiry"],
        data["quantity"]
    ])

    await message.answer(
        f"✅ Product Saved\n\n"
        f"📦 {data['name']}\n"
        f"📅 Expiry: {data['expiry']}"
    )

    await state.clear()

@dp.message(Command("show"))
async def show_products(message: Message):

    global product_cache

    rows = get_products()

    if not rows:
        await message.answer("❌ No Products Found")
        return

    product_cache = rows

    text = "📦 PRODUCT LIST\n\n"

    for i, row in enumerate(rows, start=1):
        text += f"{i}. {row[1]}\n"

    text += "\nSend product number.\nExample:\n1\n1-2-3\n1-10"

    await message.answer(text)

@dp.message(Command("search"))
async def search_command(message: Message, state: FSMContext):

    await state.set_state(SearchForm.query)

    await message.answer(
        "🔍 Send Product Name or Barcode"
    )

@dp.message(SearchForm.query)
async def search_product(message: Message, state: FSMContext):

    query = message.text.lower()

    rows = get_products()

    found = False

    for row in rows:

        name = row[1].lower()
        barcode = row[2].lower()

        if query in name or query in barcode:

            found = True

            caption = (
                f"📦 Product Found\n\n"
                f"📝 Name: {row[1]}\n"
                f"🏷 Barcode: {row[2]}\n"
                f"⚖ Weight: {row[3]}\n"
                f"📅 Expiry: {row[4]}\n"
                f"📦 Quantity: {row[5]}"
            )

            await bot.send_photo(
                message.chat.id,
                photo=row[0],
                caption=caption
            )

    if not found:
        await message.answer("❌ Product Not Found")

    await state.clear()

@dp.message()
async def product_selector(message: Message):

    global product_cache

    if not product_cache:
        return

    text = message.text.strip()

    rows = product_cache

    selected_indexes = []

    try:

        if text.count("-") == 1 and all(x.isdigit() for x in text.split("-")):

            start, end = map(int, text.split("-"))

            selected_indexes = list(range(start, end + 1))

        else:

            selected_indexes = [
                int(x) for x in text.split("-")
            ]

    except:
        return

    for idx in selected_indexes:

        if 1 <= idx <= len(rows):

            row = rows[idx - 1]

            caption = (
                f"📦 Product Details\n\n"
                f"📝 Name: {row[1]}\n"
                f"🏷 Barcode: {row[2]}\n"
                f"⚖ Weight: {row[3]}\n"
                f"📅 Expiry: {row[4]}\n"
                f"📦 Quantity: {row[5]}"
            )

            await bot.send_photo(
                message.chat.id,
                photo=row[0],
                caption=caption
            )

async def check_expiry():

    rows = get_products()

    today = datetime.today().date()

    for row in rows:

        try:

            expiry_date = datetime.strptime(
                row[4],
                "%Y-%m-%d"
            ).date()

            days_left = (expiry_date - today).days

            product_name = row[1]
            barcode = row[2]
            weight = row[3]
            image = row[0]

            if days_left <= 0:

                caption = (
                    f"❌ PRODUCT EXPIRED\n\n"
                    f"📦 Product: {product_name}\n"
                    f"🏷 Barcode: {barcode}\n"
                    f"⚖ Weight: {weight}\n"
                    f"📅 Expiry Date: {expiry_date}\n\n"
                    f"📝 Note:\n"
                    f"Remove the product from shelf immediately.\n"
                    f"Return the product if return policy available."
                )

                await bot.send_photo(
                    GROUP_ID,
                    photo=image,
                    caption=caption
                )

        except Exception as e:
            print(e)

async def main():

    scheduler = AsyncIOScheduler()

    scheduler.add_job(
        check_expiry,
        "interval",
        hours=24
    )

    scheduler.start()

    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
