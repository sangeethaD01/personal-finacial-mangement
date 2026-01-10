# Import statements
from dotenv import load_dotenv
load_dotenv()
import streamlit as st
import pandas as pd
import sqlite3
import json
import uuid
import datetime
import plotly.express as px
import os
import smtplib
import requests
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
import bcrypt

# Global constants
CATEGORIES = ["Clothes", "Entertainment", "Groceries", "Transport", "Electricity Bill", "Stationary & paper work", "Fuel", "Investments", "small expenses", "Fast-Food"]

# Define currency options
CURRENCY_OPTIONS = {
    "$ - Dollars": "$",
    "€ - Euros": "€",
    "£ - Pounds": "£",
    "¥ - Yen": "¥",
    "₹ - Rupees": "₹",
    "A$ - Australian Dollars": "A$",
    "C$ - Canadian Dollars": "C$",
    "CHF - Swiss Francs": "CHF"
}

HUGGINGFACE_API_KEY = ""
API_URL = "https://api-inference.huggingface.co/models/mistralai/Mistral-7B-Instruct-v0.1"

def get_financial_advice(user_id, expenses, budget):
    """Get AI-generated financial advice using Hugging Face API."""
    if not expenses:
        return "No expenses yet—start tracking to get advice!"

    df = pd.DataFrame(expenses)
    total_spent = df["amount"].sum()
    top_category = df.groupby("category")["amount"].sum().idxmax()

    prompt = (
        f"I’m managing my finances. This month, I spent {st.session_state.currency_symbol}{total_spent:.2f} "
        f"out of a {st.session_state.currency_symbol}{budget:.2f} budget. My biggest expense category "
        f"was {top_category}. Give me concise, practical financial advice in plain English."
    )

    headers = {"Authorization": f"Bearer {HUGGINGFACE_API_KEY}"}
    payload = {"inputs": prompt}

    try:
        response = requests.post(API_URL, headers=headers, json=payload)
        response.raise_for_status()
        advice = response.json()
        return advice[0]["generated_text"] if isinstance(advice, list) and "generated_text" in advice[0] else "Failed to get advice."
    except Exception as e:
        st.error(f"Failed to get AI advice: {str(e)}")
        return "Error fetching advice."

# Database initialization
def init_db():
    with sqlite3.connect("expenses.db") as conn:
        cursor = conn.cursor()
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS expenses (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id TEXT,
                date TEXT,
                account TEXT,
                category TEXT,
                amount REAL
            )
        """)
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS users (
                user_id TEXT PRIMARY KEY,
                username TEXT UNIQUE,
                password TEXT,
                budget REAL,
                savings_goal REAL,
                category_budgets TEXT,
                email TEXT,
                currency_symbol TEXT
            )
        """)
        conn.commit()

# Authentication functions
def hash_password(password):
    """Hash a password using bcrypt."""
    return bcrypt.hashpw(password.encode('utf-8'), bcrypt.gensalt())

def verify_password(password, hashed):
    """Verify a password against its hash."""
    return bcrypt.checkpw(password.encode('utf-8'), hashed)

def register_user(username, password, email):
    """Register a new user with a unique username and hashed password."""
    try:
        with sqlite3.connect("expenses.db") as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT username FROM users WHERE username = ?", (username,))
            if cursor.fetchone():
                return False, "Username already exists."
            user_id = str(uuid.uuid4())
            hashed_password = hash_password(password)
            cursor.execute("""
                INSERT INTO users (user_id, username, password, budget, savings_goal, category_budgets, email, currency_symbol)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """, (user_id, username, hashed_password, 0.0, 0.0, json.dumps({}), email, "$"))
            conn.commit()
            return True, user_id
    except sqlite3.Error as e:
        return False, f"Failed to register user: {str(e)}"

def login_user(username, password):
    """Authenticate a user and return their user_id if successful."""
    try:
        with sqlite3.connect("expenses.db") as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT user_id, password FROM users WHERE username = ?", (username,))
            result = cursor.fetchone()
            if result:
                user_id, hashed_password = result
                if verify_password(password, hashed_password):
                    return True, user_id
                else:
                    return False, "Incorrect password."
            return False, "Username not found."
    except sqlite3.Error as e:
        return False, f"Failed to login: {str(e)}"

# Database functions
def load_user_data_from_db(user_id):
    try:
        with sqlite3.connect("expenses.db") as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT budget, savings_goal, category_budgets, email, currency_symbol FROM users WHERE user_id = ?", (user_id,))
            result = cursor.fetchone()
            if result:
                budget, savings_goal, category_budgets, email, currency_symbol = result
                budget = float(budget) if budget is not None else 0.0
                savings_goal = float(savings_goal) if savings_goal is not None else 0.0
                category_budgets = json.loads(category_budgets) if category_budgets else {}
                email = email if email is not None else ""
                currency_symbol = currency_symbol if currency_symbol else "$"
                return budget, savings_goal, category_budgets, email, currency_symbol
            return 0.0, 0.0, {}, "", "$"
    except sqlite3.Error as e:
        st.error(f"Failed to load user data from database: {str(e)}")
        return 0.0, 0.0, {}, "", "$"

def save_user_data_to_db(user_id, budget, savings_goal, category_budgets, email):
    try:
        with sqlite3.connect("expenses.db") as conn:
            cursor = conn.cursor()
            cursor.execute("""
                UPDATE users SET budget = ?, savings_goal = ?, category_budgets = ?, email = ?, currency_symbol = ?
                WHERE user_id = ?
            """, (budget, savings_goal, json.dumps(category_budgets), email, st.session_state.currency_symbol, user_id))
            conn.commit()
    except sqlite3.Error as e:
        st.error(f"Failed to save user data to database: {str(e)}")

def add_expense_to_db(date, account, category, amount, user_id):
    try:
        with sqlite3.connect("expenses.db") as conn:
            cursor = conn.cursor()
            cursor.execute("""
                SELECT id FROM expenses 
                WHERE date = ? AND account = ? AND category = ? AND amount = ? AND user_id = ?
            """, (date, account, category, amount, user_id))
            if cursor.fetchone() is None:
                cursor.execute("""
                    INSERT INTO expenses (date, account, category, amount, user_id) 
                    VALUES (?, ?, ?, ?, ?)
                """, (date, account, category, amount, user_id))
                conn.commit()
            return True
    except sqlite3.Error as e:
        st.error(f"Failed to add expense: {str(e)}")
        return False

def load_expenses_from_db(user_id, _cache_buster=0):
    """Load expenses from the database for a given user."""
    try:
        with sqlite3.connect("expenses.db") as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT id, date, account, category, amount FROM expenses WHERE user_id = ?", (user_id,))
            rows = cursor.fetchall()
            expenses = [{"db_id": row[0], "date": row[1], "account": row[2], "category": row[3], "amount": float(row[4])} for row in rows]
            return expenses
    except sqlite3.Error as e:
        st.error(f"Failed to load expenses from database: {str(e)}")
        return []

# Email notification function
def send_budget_exceed_email(user_id, recipient_email, current_expenses, budget):
    sender_email = ""
    sender_password = os.getenv("EMAIL_PASSWORD")
    st.write(f"Debug: Sender Email = {sender_email}")
    st.write(f"Debug: Recipient Email = {recipient_email}")
    st.write(f"Debug: Sender Password = {'Set' if sender_password else 'Not set'}")
    st.write(f"Debug: Sender Password Length = {len(sender_password) if sender_password else 0}")
    if not sender_password:
        st.error("Email password not configured. Check your .env file.")
        return

    subject = f"Budget Exceeded Alert"
    body = f"""
    Dear {st.session_state.username},

    Your current month's expenses ({st.session_state.currency_symbol}{current_expenses:.2f}) have exceeded your budget ({st.session_state.currency_symbol}{budget:.2f}).

    Please review your spending in the Personal Finance Tracker.

    Regards,
    Your Finance App
    """

    msg = MIMEMultipart()
    msg['From'] = sender_email
    msg['To'] = recipient_email
    msg['Subject'] = subject
    msg.attach(MIMEText(body, 'plain'))

    try:
        st.write("Debug: Connecting to Gmail SMTP server (SSL)...")
        with smtplib.SMTP_SSL('smtp.gmail.com', 465) as server:
            st.write("Debug: Logging in to Gmail...")
            server.login(sender_email, sender_password)
            st.write("Debug: Sending email...")
            server.send_message(msg)
        st.success(f"Budget exceed notification sent to {recipient_email}!")
    except smtplib.SMTPAuthenticationError as e:
        st.error(f"Authentication failed: {str(e)}. Check the App Password for {sender_email}.")
    except Exception as e:
        st.error(f"Failed to send email: {str(e)}")

# Session state initialization
def init_session_state():
    """Initialize session state with default values."""
    defaults = {
        "authenticated": False,
        "user_id": None,
        "username": None,
        "expenses": {},
        "budget": {},
        "theme": "light",
        "savings_goal": {},
        "category_budgets": {},
        "email": {},
        "cache_buster": 0,
        "currency_symbol": "$",
        "email_sent": {}
    }
    for key, value in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = value

def save_expenses_to_csv(user_id):
    """Save expenses to a CSV file in a writable directory."""
    try:
        if st.session_state.expenses[user_id]:
            df = pd.DataFrame(st.session_state.expenses[user_id])
            df["user_id"] = user_id
            save_dir = os.path.expanduser("")
            os.makedirs(save_dir, exist_ok=True)
            file_path = os.path.join(save_dir, f"expenses_{user_id}.csv")
            df.to_csv(file_path, index=False)
            st.success(f"Expenses saved to {file_path} successfully!")
        else:
            st.warning("No expenses to save.")
    except Exception as e:
        st.error(f"Failed to save expenses to CSV: {str(e)}")

def save_expenses_to_excel(user_id):
    """Save expenses to an Excel file."""
    try:
        if st.session_state.expenses[user_id]:
            df = pd.DataFrame(st.session_state.expenses[user_id])
            df["user_id"] = user_id
            file_path = f"expenses_{user_id}.xlsx"
            df.to_excel(file_path, index=False, engine="openpyxl")
            st.success(f"Expenses saved to {file_path} successfully!")
        else:
            st.warning("No expenses to save.")
    except Exception as e:
        st.error(f"Failed to save expenses to Excel: {str(e)}")

def predict_next_month_expenses(expenses):
    """Predict next month's expenses using a simple average."""
    if len(expenses) < 3:
        return "Not enough data for prediction.", 0.0, "No insights available."
    try:
        df = pd.DataFrame(expenses)
        df["date"] = pd.to_datetime(df["date"])
        monthly_totals = df.groupby(df["date"].dt.to_period('M'))["amount"].sum()
        monthly_totals.index = monthly_totals.index.to_timestamp()
        forecast = monthly_totals.mean()
        trend = monthly_totals[-1] - monthly_totals[-2] if len(monthly_totals) >= 2 else 0
        insight = f"Spending {'increased' if trend > 0 else 'decreased'} by {st.session_state.currency_symbol}{abs(trend):.2f} from last month."
        suggestion = "Adjust spending based on predicted trends."
        return f"Predicted next month's expense: {st.session_state.currency_symbol}{forecast:.2f}", forecast, f"{insight} {suggestion}"
    except Exception as e:
        st.error(f"Prediction failed: {str(e)}")
        return "Prediction failed.", 0.0, "Unable to generate insights."

# Login Page
def login_page():
    st.title("Personal Finance Tracker - Login")
    login_tab, register_tab = st.tabs(["Login", "Register"])

    with login_tab:
        st.subheader("Login")
        username = st.text_input("Username", key="login_username")
        password = st.text_input("Password", type="password", key="login_password")
        if st.button("Login"):
            success, result = login_user(username, password)
            if success:
                st.session_state.authenticated = True
                st.session_state.user_id = result
                st.session_state.username = username
                # Load user data
                budget, savings_goal, category_budgets, email, currency_symbol = load_user_data_from_db(st.session_state.user_id)
                st.session_state.budget[st.session_state.user_id] = float(budget) if budget is not None else 0.0
                st.session_state.savings_goal[st.session_state.user_id] = float(savings_goal) if savings_goal is not None else 0.0
                st.session_state.category_budgets[st.session_state.user_id] = category_budgets if category_budgets else {cat: 0.0 for cat in CATEGORIES}
                st.session_state.email[st.session_state.user_id] = email if email is not None else ""
                st.session_state.currency_symbol = currency_symbol if currency_symbol else "$"
                st.session_state.email_sent[st.session_state.user_id] = False
                st.success("Logged in successfully!")
                st.rerun()
            else:
                st.error(result)

    with register_tab:
        st.subheader("Register")
        new_username = st.text_input("Username", key="register_username")
        new_email = st.text_input("Gmail Address", key="register_email")
        new_password = st.text_input("Password", type="password", key="register_password")
        confirm_password = st.text_input("Confirm Password", type="password", key="confirm_password")
        if st.button("Register"):
            if not new_email.endswith("@gmail.com"):
                st.error("Please provide a valid Gmail address.")
            elif new_password != confirm_password:
                st.error("Passwords do not match.")
            elif len(new_password) < 6:
                st.error("Password must be at least 6 characters long.")
            else:
                success, result = register_user(new_username, new_password, new_email)
                if success:
                    st.success("Registration successful! Please login.")
                    st.session_state.authenticated = True
                    st.session_state.user_id = result
                    st.session_state.username = new_username
                    st.session_state.budget[st.session_state.user_id] = 0.0
                    st.session_state.savings_goal[st.session_state.user_id] = 0.0
                    st.session_state.category_budgets[st.session_state.user_id] = {cat: 0.0 for cat in CATEGORIES}
                    st.session_state.email[st.session_state.user_id] = new_email
                    st.session_state.email_sent[st.session_state.user_id] = False
                    st.rerun()
                else:
                    st.error(result)

# Main App
def main_app():
    st.sidebar.title(f"Personal Finance Tracker - {st.session_state.username}")
    if st.sidebar.button("Logout"):
        st.session_state.authenticated = False
        st.session_state.user_id = None
        st.session_state.username = None
        st.rerun()

    user_id = st.session_state.user_id
    expenses = load_expenses_from_db(user_id, st.session_state.cache_buster)
    st.session_state.expenses[user_id] = expenses

    menu = st.sidebar.selectbox("Menu", ["Add Expenses", "Dashboard", "Settings"])

    if menu == "Add Expenses":
        st.header("Add Expenses")
        try:
            account = st.selectbox("Account *", ["Bank Account", "My Wallet", "PayPal"])

            with st.form(key="expense_form"):
                col1, col2 = st.columns(2)
                current_year = datetime.datetime.today().year
                years = list(range(current_year - 5, current_year + 1))
                months = ["January", "February", "March", "April", "May", "June",
                          "July", "August", "September", "October", "November", "December"]

                with col1:
                    selected_year = st.selectbox("Select Year *", years, index=len(years) - 1)
                with col2:
                    selected_month = st.selectbox("Select Month *", months, index=datetime.datetime.today().month - 1)

                try:
                    expense_date = f"{selected_year}-{str(months.index(selected_month) + 1).zfill(2)}"
                    datetime.datetime.strptime(expense_date, "%Y-%m")
                except ValueError:
                    st.error("Invalid date format. Please select a valid year and month.")
                    expense_date = None

                st.subheader("Expenses *")
                categories = CATEGORIES + ["Custom"]
                expense_data = []
                num_rows = st.number_input("Number of expense entries", min_value=1, max_value=10, value=1, step=1)

                for i in range(num_rows):
                    with st.container():
                        col1, col2 = st.columns([2, 2])
                        with col1:
                            category = st.selectbox(f"Category {i + 1}", categories, key=f"cat_{i}")
                            if category == "Custom":
                                category = st.text_input(f"Custom Category {i + 1}", key=f"custom_cat_{i}")
                                if category in CATEGORIES or category in [item["category"] for item in expense_data]:
                                    st.error(f"Custom category '{category}' already exists. Choose a unique name.")
                                    category = ""
                        with col2:
                            amount = st.number_input(f"Amount {i + 1} ({st.session_state.currency_symbol})", min_value=0.0,
                                                     step=0.01, key=f"amt_{i}")
                            amount = round(amount, 2)
                        expense_data.append({"category": category, "amount": amount})

                total_amount = sum(item["amount"] for item in expense_data)
                st.write(f"**Total Amount:** {st.session_state.currency_symbol}{total_amount:.2f}")

                col1, col2 = st.columns(2)
                with col1:
                    submit_button = st.form_submit_button("Add")
                with col2:
                    reset_button = st.form_submit_button("Reset")

                if submit_button and expense_date:
                    valid = True
                    for item in expense_data:
                        if item["amount"] <= 0:
                            st.error(f"Amount for {item['category']} must be positive.")
                            valid = False
                        if not item["category"]:
                            st.error("Category cannot be empty.")
                            valid = False
                    if valid:
                        all_added = True
                        for item in expense_data:
                            success = add_expense_to_db(expense_date, account, item["category"], item["amount"], user_id)
                            if not success:
                                all_added = False
                                st.error(f"Failed to add expense: {item['category']} - {st.session_state.currency_symbol}{item['amount']}")
                        if all_added:
                            st.session_state.cache_buster += 1
                            expenses = load_expenses_from_db(user_id, st.session_state.cache_buster)
                            st.session_state.expenses[user_id] = expenses
                            st.success("Expenses added successfully!")
                            st.rerun()
                        else:
                            st.error("Failed to add some expenses to the database.")

                if reset_button:
                    st.session_state.expenses[user_id] = []
                    st.rerun()

            if st.session_state.expenses[user_id]:
                st.subheader("Expense List")
                df = pd.DataFrame(st.session_state.expenses[user_id])
                if df.empty:
                    st.warning("No expenses to display in the DataFrame.")
                else:
                    df["ID"] = [i + 1 for i in range(len(df))]
                    if "db_id" not in df.columns:
                        st.error("Database ID (db_id) not found in expenses data.")
                    else:
                        st.write(f"Debug: Total expenses loaded = {len(st.session_state.expenses[user_id])}")
                        st.dataframe(df[["ID", "db_id", "date", "account", "category", "amount"]])
                        selected_expense_id = st.selectbox(
                            "Select an expense to delete:",
                            options=df["db_id"].tolist(),
                            format_func=lambda x: f"ID {df[df['db_id'] == x]['ID'].values[0]} - {df[df['db_id'] == x]['category'].values[0]} ({st.session_state.currency_symbol}{df[df['db_id'] == x]['amount'].values[0]:.2f})"
                        )

                        if st.button("Delete Selected Expense"):
                            if selected_expense_id:
                                try:
                                    with sqlite3.connect("expenses.db") as conn:
                                        cursor = conn.cursor()
                                        cursor.execute("SELECT COUNT(*) FROM expenses WHERE id = ? AND user_id = ?", (selected_expense_id, user_id))
                                        count = cursor.fetchone()[0]
                                        if count == 0:
                                            st.error(f"No expense found with ID {selected_expense_id} for user {user_id}.")
                                        else:
                                            cursor.execute("DELETE FROM expenses WHERE id = ? AND user_id = ?", (selected_expense_id, user_id))
                                            conn.commit()
                                            st.session_state.cache_buster += 1
                                            expenses = load_expenses_from_db(user_id, st.session_state.cache_buster)
                                            st.session_state.expenses[user_id] = expenses
                                            st.success(f"Expense with database ID {selected_expense_id} deleted successfully!")
                                            st.rerun()
                                except sqlite3.Error as e:
                                    st.error(f"Failed to delete expense: {str(e)}")
                            else:
                                st.warning("Please select an expense to delete.")
            else:
                st.warning("No expenses found for this user.")
                df = pd.DataFrame()

            if st.button("Delete All Expenses"):
                if st.session_state.expenses[user_id]:
                    try:
                        with sqlite3.connect("expenses.db") as conn:
                            cursor = conn.cursor()
                            cursor.execute("DELETE FROM expenses WHERE user_id = ?", (user_id,))
                            conn.commit()
                        st.session_state.expenses[user_id] = []
                        st.session_state.cache_buster += 1
                        st.success("All expenses have been deleted!")
                        st.rerun()
                    except sqlite3.Error as e:
                        st.error(f"Failed to delete all expenses: {str(e)}")
                else:
                    st.warning("No expenses to delete.")

            col1, col2 = st.columns(2)
            with col1:
                if st.button("Save to Excel"):
                    save_expenses_to_excel(user_id)
            with col2:
                if st.button("Save to CSV"):
                    save_expenses_to_csv(user_id)

            uploaded_file = st.file_uploader("Import Expenses from CSV", type="csv")
            if uploaded_file:
                try:
                    csv_df = pd.read_csv(uploaded_file)
                    required_columns = ["date", "account", "category", "amount"]
                    if not all(col in csv_df.columns for col in required_columns):
                        st.error("CSV must contain 'date', 'account', 'category', and 'amount' columns.")
                    else:
                        for _, row in csv_df.iterrows():
                            try:
                                datetime.datetime.strptime(row["date"], "%Y-%m")
                            except ValueError:
                                st.error(f"Invalid date format in CSV: {row['date']}. Use YYYY-MM.")
                                break
                            add_expense_to_db(row["date"], row["account"], row["category"], row["amount"], user_id)
                        st.session_state.cache_buster += 1
                        expenses = load_expenses_from_db(user_id, st.session_state.cache_buster)
                        st.session_state.expenses[user_id] = expenses
                        st.success("Expenses imported successfully!")
                        st.rerun()
                except Exception as e:
                    st.error(f"Failed to import expenses from CSV: {str(e)}")

            if st.button("Import from Bank (Mock)"):
                mock_transactions = [
                    {"date": "2025-03", "account": "Bank Account", "category": "Food", "amount": 50.0},
                    {"date": "2025-03", "account": "Bank Account", "category": "Travel", "amount": 100.0}
                ]
                for trans in mock_transactions:
                    add_expense_to_db(trans["date"], trans["account"], trans["category"], trans["amount"], user_id)
                st.session_state.cache_buster += 1
                expenses = load_expenses_from_db(user_id, st.session_state.cache_buster)
                st.session_state.expenses[user_id] = expenses
                st.success("Mock bank transactions imported!")
                st.rerun()
        except Exception as e:
            st.error(f"An error occurred in the Add Expenses section: {str(e)}")

    elif menu == "Dashboard":
        st.header("📊 Dashboard Overview")
        currency_symbol = st.session_state.currency_symbol

        try:
            st.subheader("📋 Summary")
            col1, col2, col3 = st.columns(3)
            prediction_text, predicted_expense, ai_suggestion = predict_next_month_expenses(st.session_state.expenses[user_id])
            expenses = load_expenses_from_db(user_id, st.session_state.cache_buster)
            df = pd.DataFrame(expenses, columns=["db_id", "date", "account", "category", "amount"])
            if not df.empty:
                df["date"] = pd.to_datetime(df["date"])
                df["amount"] = df["amount"].astype(float)
            else:
                st.warning("No expenses found for this user.")
                df = pd.DataFrame(columns=["db_id", "date", "account", "category", "amount"])

            current_month = datetime.datetime.now().strftime('%Y-%m')
            current_expenses = df[df["date"].astype(str).str[:7] == current_month]["amount"].sum()

            with col1:
                st.metric("Total Expenses (Current Month)", f"{currency_symbol}{current_expenses:.2f}")
            with col2:
                budget_remaining = st.session_state.budget[user_id] - current_expenses
                st.metric("Budget Remaining", f"{currency_symbol}{budget_remaining:.2f}")
            with col3:
                st.metric("Predicted Next Month", f"{currency_symbol}{predicted_expense:.2f}" if predicted_expense else "N/A")

            if predicted_expense == 0:
                st.warning("⚠️ Not enough data to predict next month's expenses.")
            else:
                st.subheader("📈 Expense Prediction")
                st.write(prediction_text)

            st.subheader("💡 Financial Insights")
            st.info(ai_suggestion)

            st.subheader("🤓 AI Financial Advice (Powered by Mistral)")
            advice = get_financial_advice(user_id, st.session_state.expenses[user_id], st.session_state.budget[user_id])
            st.write(advice)

            budget_progress = current_expenses / st.session_state.budget[user_id] * 100 if st.session_state.budget[user_id] > 0 else 0
            st.subheader("💰 Budget Tracking")
            st.write(
                f"Current Month Spending: {currency_symbol}{current_expenses:.2f} / Budget: {currency_symbol}{st.session_state.budget[user_id]:.2f} ({budget_progress:.1f}%)")

            if budget_progress < 50:
                bar_color = "#2ecc71"  # Green
            elif 50 <= budget_progress <= 75:
                bar_color = "#FE4F2D"  # Orange
            else:
                bar_color = "#e74c3c"  # Red

            display_progress = min(budget_progress, 100)
            st.markdown(
                f"""
                <div style="width: 100%; background-color: #e0e0e0; border-radius: 4px; overflow: hidden;">
                    <div style="width: {display_progress}%; background-color: {bar_color}; height: 8px; transition: width 0.3s ease-in-out; border-radius: 4px;">
                    </div>
                </div>
                """,
                unsafe_allow_html=True
            )

            if budget_progress > 80:
                st.warning("⚠️ Approaching budget limit!")
            if budget_progress > 100:
                st.error("🚨 Budget exceeded!")
                st.write(f"Debug: Recipient Email = {st.session_state.email.get(user_id, 'Not set')}")
                st.write(f"Debug: Email Sent Flag = {st.session_state.email_sent.get(user_id, False)}")
                if st.session_state.email.get(user_id) and not st.session_state.email_sent.get(user_id, False):
                    st.write("Debug: Attempting to send email...")
                    send_budget_exceed_email(user_id, st.session_state.email[user_id], current_expenses,
                                             st.session_state.budget[user_id])
                    st.session_state.email_sent[user_id] = True
                else:
                    st.write("Debug: Email not sent - either no email set or email already sent.")
            if budget_progress <= 100 and st.session_state.email_sent.get(user_id, False):
                st.session_state.email_sent[user_id] = False

            savings_progress = st.session_state.budget[user_id] - current_expenses
            st.subheader("💰 Savings Goal")
            st.write(f"Savings Progress: {currency_symbol}{savings_progress:.2f} / Goal: {currency_symbol}{st.session_state.savings_goal[user_id]:.2f}")
            if savings_progress >= st.session_state.savings_goal[user_id]:
                st.success("🎉 Savings goal met!")
            else:
                st.warning(f"Need {currency_symbol}{st.session_state.savings_goal[user_id] - savings_progress:.2f} more to meet goal.")

            st.subheader("📊 Category Insights")
            category_trends = df.groupby(["date", "category"])["amount"].sum().unstack().fillna(0)
            if len(category_trends) >= 2:
                category_changes = category_trends.pct_change().iloc[-1] * 100
                data = []
                for cat, change in category_changes.items():
                    if not pd.isna(change) and change != 0:
                        data.append({"Category": cat, "Change (%)": change, "Trend": "Up" if change > 0 else "Down"})
                if data:
                    insights_df = pd.DataFrame(data)
                    insights_df["Change (%)"] = insights_df["Change (%)"].apply(lambda x: f"{abs(x):.1f}%")
                    def highlight_trend(row):
                        color = "green" if row["Trend"] == "Up" else "red"
                        return [f"color: {color}" if col == "Trend" else "" for col in insights_df.columns]
                    st.dataframe(insights_df.style.apply(highlight_trend, axis=1), use_container_width=True)
                else:
                    st.write("No significant changes in category spending.")
            else:
                st.write("Not enough data to analyze category trends.")
            highest_cat = category_trends.iloc[-1].idxmax() if not category_trends.empty else "N/A"
            highest_amount = category_trends.iloc[-1].max() if not category_trends.empty else 0
            st.write(f"Highest spending category this month: {highest_cat} ({currency_symbol}{highest_amount:.2f})" if not category_trends.empty else "No data available.")

            st.subheader("📊 Category Budget Tracking")
            current_month = f"{datetime.datetime.today().year}-{str(datetime.datetime.today().month).zfill(2)}"
            data = []
            for cat, budget in st.session_state.category_budgets[user_id].items():
                cat_spent = df[df["category"] == cat][df["date"].astype(str).str[:7] == current_month]["amount"].sum()
                status = "Within Budget"
                percentage = (cat_spent / budget * 100) if budget > 0 else 0
                if budget > 0:
                    if cat_spent > budget:
                        status = f"Overspent by {currency_symbol}{cat_spent - budget:.2f}"
                    elif cat_spent == budget:
                        status = "At Budget Limit"
                else:
                    status = "No Budget Set"
                data.append({
                    "Category": cat,
                    f"Spent ({currency_symbol})": cat_spent,
                    f"Budget ({currency_symbol})": budget,
                    "Progress (%)": percentage,
                    "Status": status
                })

            if data:
                budget_df = pd.DataFrame(data)
                budget_df["Progress (%)"] = budget_df["Progress (%)"].apply(lambda x: f"{x:.1f}%")
                def highlight_status(row):
                    color = "red" if "Overspent" in row["Status"] else "orange" if row["Status"] == "At Budget Limit" else "green" if row["Status"] == "Within Budget" else "gray"
                    return [f"color: {color}" if col == "Status" else "" for col in budget_df.columns]
                def highlight_row(row):
                    if "Overspent" in row["Status"]:
                        return ["background-color: #ffcccc"] * len(row)
                    elif row["Status"] == "At Budget Limit":
                        return ["background-color: #fff3cd"] * len(row)
                    else:
                        return [""] * len(row)
                st.dataframe(budget_df.style.apply(highlight_status, axis=1).apply(highlight_row, axis=1), use_container_width=True)
            else:
                st.write("No budget data to display.")

            current_year = datetime.datetime.today().year
            years = list(range(current_year - 5, current_year + 1))
            months = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"]

            st.subheader("📆 Select Months to Compare Expenses")
            col1, col2 = st.columns(2)
            with col1:
                selected_year1 = st.selectbox("Select Current Year", years, index=len(years) - 1)
                selected_month1 = st.selectbox("Select Current Month", months, index=datetime.datetime.today().month - 1)
            with col2:
                selected_year2 = st.selectbox("Select Previous Year", years, index=len(years) - 1)
                selected_month2 = st.selectbox("Select Previous Month", months, index=datetime.datetime.today().month - 2)

            month1 = pd.to_datetime(f"{selected_year1}-{str(months.index(selected_month1) + 1).zfill(2)}")
            month2 = pd.to_datetime(f"{selected_year2}-{str(months.index(selected_month2) + 1).zfill(2)}")

            df["year_month"] = df["date"].astype(str).str[:7]
            df_month1 = df[df["year_month"] == month1.strftime('%Y-%m')]
            df_month2 = df[df["year_month"] == month2.strftime('%Y-%m')]

            total_expenses_month1 = df_month1["amount"].sum() if not df_month1.empty else 0
            total_expenses_month2 = df_month2["amount"].sum() if not df_month2.empty else 0

            st.subheader("📊 Expense Trend Analysis")
            if total_expenses_month1 > total_expenses_month2:
                st.error(f"⚠️ Warning: Your current month's expenses ({currency_symbol}{total_expenses_month1:.2f}) are **higher** than the previous month's ({currency_symbol}{total_expenses_month2:.2f}).")
            elif total_expenses_month1 > total_expenses_month2 * 0.8:
                st.warning(f"🔶 Caution: Your current month's expenses ({currency_symbol}{total_expenses_month1:.2f}) are **close** to the previous month's ({currency_symbol}{total_expenses_month2:.2f}).")
            else:
                st.success(f"✅ Good job! Your current month's expenses ({currency_symbol}{total_expenses_month1:.2f}) are **lower** than the previous month's ({currency_symbol}{total_expenses_month2:.2f}).")

            category_totals_month1 = df_month1.groupby("category")["amount"].sum()
            category_totals_month2 = df_month2.groupby("category")["amount"].sum()

            st.subheader("📊 Monthly Expense Comparison")
            fig1 = px.pie(values=category_totals_month1, names=category_totals_month1.index, title=f"Expense Distribution - {month1.strftime('%B %Y')}")
            fig2 = px.pie(values=category_totals_month2, names=category_totals_month2.index, title=f"Expense Distribution - {month2.strftime('%B %Y')}")
            st.plotly_chart(fig1, use_container_width=True)
            st.plotly_chart(fig2, use_container_width=True)

            st.subheader("📈 Monthly Expense Trend (Interactive)")
            monthly_expenses = df.groupby("year_month")["amount"].sum().reset_index()
            if not monthly_expenses.empty:
                fig = px.line(monthly_expenses, x="year_month", y="amount", title="Monthly Expense Trend",
                              labels={"year_month": "Month", "amount": f"Total Expenses ({currency_symbol})"})
                fig.update_traces(mode="lines+markers", line_shape="spline")
                fig.update_layout(font_color="#000000", xaxis=dict(gridcolor="gray", zerolinecolor="gray", tickfont=dict(color="#000000")),
                                  yaxis=dict(gridcolor="gray", zerolinecolor="gray", tickfont=dict(color="#000000")))
                fig.update_traces(line_color="#00BFFF", marker=dict(size=8, color="#00BFFF"))
                st.plotly_chart(fig, use_container_width=True)
            else:
                st.warning("⚠️ No monthly expense data available.")

            st.subheader("📅 Expense Trend (Category Breakdown)")
            time_granularity = st.radio("Select Time Granularity", options=["Monthly", "Quarterly", "Annual"], horizontal=True)
            if time_granularity == "Monthly":
                df["time_period"] = df["date"].astype(str).str[:7]
                title = "Monthly Expense Trend (Category Breakdown)"
                x_label = "Month"
            elif time_granularity == "Quarterly":
                df["year"] = df["date"].dt.year
                df["quarter"] = df["date"].dt.quarter
                df["time_period"] = df["year"].astype(str) + "-Q" + df["quarter"].astype(str)
                title = "Quarterly Expense Trend (Category Breakdown)"
                x_label = "Quarter"
            else:
                df["time_period"] = df["date"].dt.year.astype(str)
                title = "Annual Expense Trend (Category Breakdown)"
                x_label = "Year"

            category_expenses = df.groupby(["time_period", "category"])["amount"].sum().reset_index()
            if not category_expenses.empty:
                fig = px.bar(category_expenses, x="time_period", y="amount", color="category", title=title,
                             labels={"time_period": x_label, "amount": f"Total Expenses ({currency_symbol})"}, barmode="stack")
                fig.update_layout(font_color="#000000", xaxis=dict(gridcolor="gray", zerolinecolor="gray", tickfont=dict(color="#000000"), title=x_label),
                                  yaxis=dict(gridcolor="gray", zerolinecolor="gray", tickfont=dict(color="#000000"), title=f"Total Expenses ({currency_symbol})"),
                                  legend_title_text="Category", legend=dict(font=dict(color="#000000"), title_font_color="#000000"))
                fig.update_traces(hovertemplate=f"<b>%{{x}}</b><br>Category: %{{y}}<br>Amount: {currency_symbol}%{{customdata:.2f}}<extra></extra>", customdata=category_expenses["amount"])
                st.plotly_chart(fig, use_container_width=True)
            else:
                st.warning(f"⚠️ No {time_granularity.lower()} expense data available.")

            st.subheader("🗑 Delete All Expenses")
            if st.button("Delete All Expenses"):
                if st.session_state.expenses[user_id]:
                    try:
                        with sqlite3.connect("expenses.db") as conn:
                            cursor = conn.cursor()
                            cursor.execute("DELETE FROM expenses WHERE user_id = ?", (user_id,))
                            conn.commit()
                        st.session_state.expenses[user_id] = []
                        st.session_state.cache_buster += 1
                        st.success("All expenses have been deleted!")
                        st.rerun()
                    except sqlite3.Error as e:
                        st.error(f"Failed to delete all expenses: {str(e)}")
                else:
                    st.warning("No expenses to delete.")
        except Exception as e:
            st.error(f"An error occurred in the Dashboard section: {str(e)}")

    elif menu == "Settings":
        st.header("⚙️ Settings")
        try:
            st.write("Select your currency:")
            selected_currency = st.selectbox(
                "Currency",
                options=list(CURRENCY_OPTIONS.keys()),
                index=list(CURRENCY_OPTIONS.values()).index(st.session_state.currency_symbol),
                key="currency_select"
            )
            st.session_state.currency_symbol = CURRENCY_OPTIONS[selected_currency]

            currency_symbol = st.session_state.currency_symbol

            st.subheader("Monthly Budget")
            monthly_budget = st.number_input(
                f"Set Monthly Budget ({currency_symbol})",
                min_value=0.0,
                value=float(st.session_state.budget.get(user_id, 0.0)),
                key=f"monthly_budget_{user_id}"
            )

            st.subheader("Savings Goal")
            savings_goal = st.number_input(
                f"Set Monthly Savings Goal ({currency_symbol})",
                min_value=0.0,
                value=float(st.session_state.savings_goal.get(user_id, 0.0)),
                key=f"savings_goal_{user_id}"
            )

            st.subheader("Category Budgets")
            category_budgets = {}
            for cat in CATEGORIES:
                category_budgets[cat] = st.number_input(
                    f"{cat} Budget ({currency_symbol})",
                    min_value=0.0,
                    value=float(st.session_state.category_budgets[user_id].get(cat, 0.0)),
                    key=f"budget_{cat}_{user_id}"
                )

            st.subheader("Notification Email")
            st.write(f"Notifications will be sent to: {st.session_state.email.get(user_id, 'Not set')}")
            st.info("To change your notification email, please contact support or re-register with a new Gmail address.")

            if st.button("Test Email Notification"):
                if st.session_state.email.get(user_id):
                    send_budget_exceed_email(user_id, st.session_state.email[user_id], 150.0, 100.0)
                else:
                    st.error("No email set for this user.")

            if st.button("Save", key="save_settings"):
                st.session_state.budget[user_id] = monthly_budget
                st.session_state.savings_goal[user_id] = savings_goal
                st.session_state.category_budgets[user_id] = category_budgets
                save_user_data_to_db(
                    user_id,
                    st.session_state.budget[user_id],
                    st.session_state.savings_goal[user_id],
                    st.session_state.category_budgets[user_id],
                    st.session_state.email[user_id]
                )
                st.session_state.cache_buster += 1
                st.success("Settings updated!")

            st.subheader("💾 Backup & Restore")
            if st.button("Backup Database"):
                try:
                    with sqlite3.connect("expenses.db") as conn:
                        with open("expenses_backup.db", "wb") as f:
                            for line in conn.iterdump():
                                f.write(f"{line}\n".encode("utf-8"))
                    st.success("Database backed up to expenses_backup.db")
                except Exception as e:
                    st.error(f"Failed to backup database: {str(e)}")

            restore_file = st.file_uploader("Restore Database", type="db")
            if restore_file:
                try:
                    with open("expenses.db", "wb") as f:
                        f.write(restore_file.read())
                    st.success("Database restored! Restart the app.")
                except Exception as e:
                    st.error(f"Failed to restore database: {str(e)}")
        except Exception as e:
            st.error(f"An error occurred in the Settings section: {str(e)}")

# App Logic
init_db()
st.set_page_config(
    page_title="Personal Finance Management System",
    layout="wide",
    initial_sidebar_state="expanded",
)
init_session_state()

if not st.session_state.authenticated:
    login_page()
else:
    main_app()