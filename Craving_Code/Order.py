# IMPORTING DEPENDENCIES

import json
import os
import random
from datetime import datetime
from typing import Dict, List, Optional
from zoneinfo import ZoneInfo

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fpdf import FPDF
from mysql.connector.errors import IntegrityError
from mysql.connector import pooling
from pydantic import BaseModel

# API

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# SECRETS

load_dotenv()

# POOLING

conn_pool = pooling.MySQLConnectionPool(
    pool_name="order_pool",
    pool_size=8,
    pool_reset_session=True,
    host=os.getenv("DB_HOST"),
    password=os.getenv("DB_PASSWORD"),
    user=os.getenv("DB_USER"),
    database=os.getenv("DATABASE1"),
)

# CLASSES


class orderInfo(BaseModel):
    name: str
    order: str
    payment: str
    items: List[Dict]
    address: Optional[str] = None


class orderResult(BaseModel):
    text: str
    bill_no: Optional[str] = None
    filename: Optional[str] = None


class response(BaseModel):
    status_code: int
    info: orderResult
    filename: Optional[str] = None


class ThermalReceipt(FPDF): # AI written

    def __init__(self):

        # 80mm width is the standard size for thermal receipt rolls

        super().__init__(orientation="P", unit="mm", format=(80, 180))
        self.set_margins(5, 5, 5)
        self.set_auto_page_break(auto=True, margin=5)

    def draw_divider(self):
        self.ln(1)
        self.set_font("Arial", "", 10)

        # Replicating the exact receipt divider style from the image

        self.cell(
            0,
            3,
            "--------------------------------------------------------",
            ln=True,
            align="C",
        )
        self.ln(1)


# RECIEPT FUNCTION


def receipt(
    bill_no: int,
    customer_name: str,
    order_type: str,
    payment_method: str,
    items_list: List[Dict],
    delivery_address: str = "N/A",
):

    # REST. INFO HARDCODING

    restaurant_name = "CRAVING CRUST"
    restaurant_address = "Main Bostan Colony near mordern public high school"
    contact_number = "0326-446414"
    website_name = "cravingcrust.app"

    # ADDT. INFO DYNAMIC CODING

    pk_now = datetime.now(ZoneInfo("Asia/Karachi"))
    date_of_order = pk_now.strftime("%Y/%m/%d")
    time_of_order = pk_now.strftime("%H:%M:%S")
    order_items = items_list if items_list else []
    subtotal = sum(item["qty"] * item["price"] for item in order_items)
    delivery_fee = 50.00 if order_type.lower() == "delivery" else 0.00
    total_amount = subtotal + delivery_fee
    unique_filename = f"receipt_{bill_no}.pdf"

    # PDF JUNK LOGIC (AI WRITTEN)

    pdf = ThermalReceipt()
    pdf.add_page()

    # 1. Header Section (Restaurant Details)

    pdf.set_font("Arial", "B", 14)
    pdf.cell(0, 6, restaurant_name, ln=True, align="C")
    pdf.ln(2)

    pdf.set_font("Arial", "", 9)
    pdf.cell(0, 4, restaurant_address, ln=True, align="C")
    pdf.cell(0, 4, f"Phone: {contact_number}", ln=True, align="C")
    pdf.cell(0, 4, website_name, ln=True, align="C")
    pdf.cell(0, 4, f"{date_of_order} at {time_of_order}", ln=True, align="C")
    pdf.cell(0, 4, f"Bill No. {bill_no}", ln=True, align="C")

    pdf.draw_divider()

    # 2. Customer & Logistics Section

    pdf.set_font("Arial", "B", 9)
    pdf.cell(0, 4, f"CUSTOMER: {customer_name.upper()}", ln=True)
    pdf.set_font("Arial", "", 9)
    pdf.cell(0, 4, f"ORDER TYPE: {order_type.upper()}", ln=True)
    pdf.cell(0, 4, f"PAYMENT: {payment_method}", ln=True)
    if (
        order_type.lower() == "delivery"
    ):  # MultiCell ensures long addresses wrap nicely within the narrow receipt width
        pdf.multi_cell(0, 4, f"DELIVERY ADDR: {delivery_address}")

    pdf.draw_divider()

    # 3. Items Table Header

    pdf.set_font("Arial", "B", 9)
    pdf.cell(10, 5, "QTY", align="L")
    pdf.cell(40, 5, "ITEM", align="L")
    pdf.cell(20, 5, "PRICE", align="R", ln=True)
    pdf.ln(1)

    # 4. Items Table Rows

    pdf.set_font("Arial", "", 9)
    for item in order_items:
        pdf.cell(10, 5, str(item["qty"]), align="L")
        pdf.cell(40, 5, item["name"], align="L")
        pdf.cell(20, 5, f"Rs. {item['price']:.2f}", align="R", ln=True)

    pdf.draw_divider()

    # 5. Financial Summary Block

    pdf.cell(45, 5, "SUBTOTAL", align="L")
    pdf.cell(25, 5, f"Rs. {subtotal:.2f}", align="R", ln=True)

    if order_type.lower() == "delivery":
        pdf.cell(45, 5, "DELIVERY FEE", align="L")
        pdf.cell(25, 5, f"Rs. {delivery_fee:.2f}", align="R", ln=True)

    pdf.draw_divider()

    # 6. Grand Total

    pdf.set_font("Arial", "B", 11)
    pdf.cell(45, 6, "=TOTAL:", align="L")
    pdf.cell(25, 6, f"Rs. {total_amount:.2f}", align="R", ln=True)
    pdf.ln(5)

    # 7. Footer Greeting

    pdf.set_font("Arial", "", 9)
    pdf.cell(0, 4, "THANK YOU FOR EATING WITH US!", ln=True, align="C")
    pdf.cell(0, 4, "PLEASE COME AGAIN", ln=True, align="C")

    # OUTPUT FILE

    BASE_DIR = os.path.dirname(os.path.abspath(__file__))
    pdf_path = os.path.join(BASE_DIR, "receipts", unique_filename)

    pdf.output(pdf_path)

    receipt_dict = {
        "order_items": order_items,
        "total_amount": total_amount,
        "date_of_order": date_of_order,
        "time_of_order": time_of_order,
        "filename": unique_filename,
    }

    return receipt_dict


# ORDER FUNCTION


def order(
    customer_name: str,
    order_type: str,
    payment_method: str,
    items_list: List[Dict],
    delivery_address: str = "N/A",
):


    try:
        conn = conn_pool.get_connection()
        cursor = conn.cursor()
    except Exception as e:
        try:
            cursor.close()
        except Exception:
            pass
        try:
            conn.close()
        except Exception:
            pass
        print(str(e))
        order_dict = {
            "text": "something went wrong at getting orders db. PLEASE try again shortly"
        }
        return order_dict

    # PUTTING BILL NO IN DATABASE

    unique_bill_no = False

    while unique_bill_no == False:
        try:
            bill_no = f"{random.randint(0, 999999):06d}"
            cursor.execute("INSERT INTO orders (bill_no) VALUES (%s)", (bill_no,))
            conn.commit()
            break
        except IntegrityError:
            try:
                conn.rollback()
            except Exception:
                pass
            continue
        except Exception as e:
            try:
                conn.rollback()
            except Exception:
                pass
            try:
                cursor.close()
            except Exception:
                pass
            try:
                conn.close()
            except Exception:
                pass
            print(str(e))
            order_dict = {
                "text": "something went wrong at bill_no generation. PLEASE try again shortly"
            }
            return order_dict

    # RECIEPT GENERATION

    try:
        receipt_dict = receipt(
            bill_no,
            customer_name,
            order_type,
            payment_method,
            items_list,
            delivery_address,
        )
    except Exception as e:
        order_dict = {
            "text": "Something went wrong at PDF generation. Contact the restaurant for manual order"
        }
        return order_dict

    order_items = receipt_dict.get("order_items")
    total_amount = receipt_dict.get("total_amount")
    date_of_order = receipt_dict.get("date_of_order")
    time_of_order = receipt_dict.get("time_of_order")
    filename = receipt_dict.get("filename")

    # UPDATE DATABASE

    items_json = json.dumps(order_items)
    try:
        cursor.execute(
            "UPDATE orders SET name=%s, items=%s, amount=%s, order_date=%s, order_time=%s, type_of_order=%s, payment_method=%s WHERE bill_no=%s",
            (
                customer_name,
                items_json,
                total_amount,
                date_of_order,
                time_of_order,
                order_type,
                payment_method,
                bill_no,
            ),
        )
        conn.commit()
    except Exception as e:
        print(str(e))
        try:
            conn.rollback()
        except Exception:
            pass
        order_dict = {
            "text": "Order reserved, but saving details failed. Please contact the restaurant with this bill number.",
            "bill_no": bill_no,
        }
        return order_dict
    finally:
        try:
            cursor.close()
        except Exception:
            pass
        try:
            conn.close()
        except Exception:
            pass

    # RETURN SUCCESS

    order_dict = {
        "text": f"your order {bill_no} has been placed successfully",
        "bill_no": bill_no,
        "filename": filename,
    }
    return order_dict


# API POST REQUEST


@app.post("/order", response_model=response, status_code=status.HTTP_201_CREATED)
def user_order(input: orderInfo):
    try:
        info = order(input.name, input.order, input.payment, input.items, input.address)
        filename = info.get("filename")
        return response(status_code=200, info=info, filename=filename)
    except Exception as e:
        print(e)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="An error occurred while processing your order.",
        )


# SENDING THE RECIEPT


@app.get("/order/download_reciept/{filename}")
def download_reciept(filename: str):
    try:
        safe_filename = os.path.basename(filename)
        BASE_DIR = os.path.dirname(os.path.abspath(__file__))
        pdf_path = os.path.join(BASE_DIR, "receipts", safe_filename)
        return FileResponse(
            path=pdf_path, media_type="application/pdf", filename=filename
        )
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Receipt not found")
    except OSError:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="An error occurred while processing your request.",
        )
    except Exception as e:
        print(e)
        raise HTTPException(status_code=422, detail="Technical Issue")
    


# DELETING A DOWNLOAADED RECIEPT FROM THE SERVER


@app.delete("/order/downloaded")
def remove_downloaded_reciept(filename: str):
    try:
        safe_filename = os.path.basename(filename)
        BASE_DIR = os.path.dirname(os.path.abspath(__file__))
        pdf_path = os.path.join(BASE_DIR, "receipts", safe_filename)
        os.remove(pdf_path)
        msg = "File deleted successfully."
        return msg
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Receipt not found")
    except OSError:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="An error occurred while processing your request.",
        )
    except Exception as e:
        print(e)
        raise HTTPException(status_code=422, detail="Technical Issue")