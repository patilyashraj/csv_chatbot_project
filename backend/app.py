from flask import Flask, jsonify, request, send_from_directory, abort
from flask_cors import CORS
import os
from datetime import datetime, timedelta
from flask_sqlalchemy import SQLAlchemy
from werkzeug.security import generate_password_hash, check_password_hash
from flask_jwt_extended import create_access_token, jwt_required, JWTManager, get_jwt_identity
from werkzeug.utils import secure_filename
import pandas as pd
import matplotlib.pyplot as plt
import seaborn as sns
import uuid
from sqlalchemy import inspect
from langchain_experimental.agents import create_pandas_dataframe_agent
from langchain_openai import OpenAI
from langchain_huggingface import HuggingFaceEndpoint # Updated import
from dotenv import load_dotenv

load_dotenv()

app = Flask(__name__, static_url_path='/uploads', static_folder='uploads')
app.instance_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'instance')
CORS(app)

# Configuration
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///' + os.path.join(app.instance_path, 'site.db')
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
app.config['SECRET_KEY'] = 'your-flask-secret-key' # Replace with a strong, random key in production
app.config['JWT_SECRET_KEY'] = 'your-jwt-secret-key' # Replace with a strong, random key
app.config['JWT_ACCESS_TOKEN_EXPIRES'] = timedelta(hours=1)


db = SQLAlchemy(app)
jwt = JWTManager(app)

# Configuration for aggressive database reset in development
DEBUG_DB_RESET = True # Set to False in production!

# Ensure database is clean for development - moved to /init-db
# with app.app_context():
#     db_path = app.config['SQLALCHEMY_DATABASE_URI'].replace('sqlite:///', '')
#     print(f"Attempting to use database at: {db_path}")
#     if DEBUG_DB_RESET and os.path.exists(db_path):
#         try:
#             os.remove(db_path)
#             print(f"[DEBUG] Successfully deleted existing database: {db_path}")
#         except OSError as e:
#             print(f"[ERROR] Could not delete database {db_path}: {e}")
#             print("Please ensure the Flask server is stopped and any other processes are not locking the database file.")
# 
#     print("[DEBUG] Calling db.create_all()")
#     db.create_all()
#     print("[DEBUG] db.create_all() completed.")
#     print(f"[DEBUG] Registered tables: {db.metadata.tables.keys()}")
# 
#     # Verify tables created with raw SQL
#     try:
#         with db.engine.connect() as connection:
#             inspector = inspect(db.engine)
#             print(f"[DEBUG] Tables after create_all(): {inspector.get_table_names()}")
#             for table_name in inspector.get_table_names():
#                 columns = inspector.get_columns(table_name)
#                 print(f"[DEBUG] Columns for table {table_name}: {[col['name'] for col in columns]}")
#     except Exception as e:
#         print(f"[ERROR] Error inspecting database: {e}")


# New endpoint to initialize the database
@app.route('/init-db')
def init_db():
    with app.app_context():
        db_path = app.config['SQLALCHEMY_DATABASE_URI'].replace('sqlite:///', '')
        print(f"[INIT-DB] Attempting to use database at: {db_path}")

        # Optional: Aggressively delete existing database if DEBUG_DB_RESET is True
        if DEBUG_DB_RESET and os.path.exists(db_path):
            try:
                os.remove(db_path)
                print(f"[INIT-DB] Successfully deleted existing database: {db_path}")
            except OSError as e:
                return jsonify({'message': f'Error deleting existing database: {e}. Please ensure the Flask server is stopped.'}), 500

        try:
            print("[INIT-DB] Calling db.create_all()")
            db.create_all()
            print("[INIT-DB] db.create_all() completed.")

            # Verify tables created with raw SQL
            inspector = inspect(db.engine)
            tables = inspector.get_table_names()
            print(f"[INIT-DB] Tables after create_all(): {tables}")
            for table_name in tables:
                columns = inspector.get_columns(table_name)
                print(f"[INIT-DB] Columns for table {table_name}: {[col['name'] for col in columns]}")

            return jsonify({'message': 'Database initialized successfully.', 'tables': tables}), 200
        except Exception as e:
            print(f"[INIT-DB] Error during db.create_all(): {e}")
            return jsonify({'message': f'Error initializing database: {e}'}), 500

# Configure LLM
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
HUGGINGFACEHUB_API_TOKEN = os.getenv("HUGGINGFACEHUB_API_TOKEN")

llm = None
if OPENAI_API_KEY:
    llm = OpenAI(openai_api_key=OPENAI_API_KEY, temperature=0)
    print("[INFO] Using OpenAI LLM.")
elif HUGGINGFACEHUB_API_TOKEN:
    llm = HuggingFaceEndpoint(
        repo_id="HuggingFaceH4/zephyr-7b-beta",  # Updated model to Zephyr 7B
        huggingfacehub_api_token=HUGGINGFACEHUB_API_TOKEN,
        temperature=0.2,
        max_new_tokens=512,
        task="text2text-generation"
    )
    print("[INFO] Using HuggingFace LLM (HuggingFaceH4/zephyr-7b-beta).")
else:
    print("[WARNING] No OpenAI API key or HuggingFace token found. Natural language query interpretation will not be available.")

# Helper function to create LangChain agent
def create_agent(df):
    return create_pandas_dataframe_agent(llm, df, verbose=True, allow_dangerous_code=True)

# JWT Error Handler
@jwt.invalid_token_loader
def invalid_token_callback(callback_response):
    print(f"Invalid token error: {callback_response}")
    return jsonify({'message': 'Signature verification failed. Token is invalid.'}), 422

@jwt.unauthorized_loader
def unauthorized_callback(callback_response):
    print(f"Unauthorized error: {callback_response}")
    return jsonify({'message': 'Missing or invalid token. Authorization header required.'}), 401

@jwt.expired_token_loader
def expired_token_callback(callback_response):
    print(f"Expired token error: {callback_response}")
    return jsonify({'message': 'Token has expired.'}), 401


# User Model
class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    password_hash = db.Column(db.String(120), nullable=False)
    chat_sessions = db.relationship('ChatSession', backref='user', lazy=True)

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)

    def __repr__(self):
        return f'<User {self.username}>'

# ChatSession Model
class ChatSession(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    name = db.Column(db.String(120), nullable=False)
    csv_filepath = db.Column(db.String(255), nullable=True) # Path to the CSV used in this session
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    messages = db.relationship('ChatHistory', backref='session', lazy=True)

    def __repr__(self):
        return f"<ChatSession {self.id} - {self.name}>"

# ChatHistory Model
class ChatHistory(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    session_id = db.Column(db.Integer, db.ForeignKey('chat_session.id'), nullable=False)
    timestamp = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    message = db.Column(db.Text, nullable=False)
    sender = db.Column(db.String(10), nullable=False) # 'user' or 'bot'
    image_url = db.Column(db.String(255), nullable=True) # To store URL of generated plots

    def __repr__(self):
        return f"<Chat {self.id} - {self.sender}: {self.message[:20]}...>"

# Create database tables
with app.app_context():
    db.create_all()

# User registration route
@app.route('/signup', methods=['POST'])
def signup():
    data = request.get_json()
    username = data.get('username')
    password = data.get('password')

    if not username or not password:
        return jsonify({'message': 'Username and password are required'}), 400

    if User.query.filter_by(username=username).first():
        return jsonify({'message': 'Username already exists'}), 409

    new_user = User(username=username)
    new_user.set_password(password)
    db.session.add(new_user)
    db.session.commit()

    return jsonify({'message': 'User created successfully'}), 201

# User login route
@app.route('/login', methods=['POST'])
def login():
    data = request.get_json()
    username = data.get('username')
    password = data.get('password')

    user = User.query.filter_by(username=username).first()

    if user and user.check_password(password):
        access_token = create_access_token(identity=str(user.id))
        return jsonify(access_token=access_token), 200
    else:
        return jsonify({'message': 'Invalid credentials'}), 401

@app.route('/')
def home():
    return jsonify({'message': 'Welcome to the CSV Analysis Chatbot API!'})

UPLOAD_FOLDER = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'uploads')
app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER

# Ensure upload folder exists
with app.app_context():
    if not os.path.exists(UPLOAD_FOLDER):
        os.makedirs(UPLOAD_FOLDER)


@app.route('/upload', methods=['POST'])
@jwt_required()
def upload_file():
    user_id = get_jwt_identity()
    print(f"User ID: {user_id}")

    session_id = request.form.get('session_id')
    if not session_id:
        return jsonify({'message': 'Session ID is required for file upload.'}), 400
    
    session = ChatSession.query.get(session_id)
    if not session or session.user_id != int(user_id):
        return jsonify({'message': 'Chat session not found or does not belong to user.'}), 404

    user_folder = os.path.join(app.config['UPLOAD_FOLDER'], str(user_id))
    print(f"User folder: {user_folder}")
    if not os.path.exists(user_folder):
        os.makedirs(user_folder)
        print(f"Created user folder: {user_folder}")

    if 'file' not in request.files:
        print("No file part in request.files")
        return jsonify({'message': 'No file part in the request'}), 400

    file = request.files['file']
    print(f"File received: {file.filename}")

    if file.filename == '':
        print("No selected file")
        return jsonify({'message': 'No selected file'}), 400

    if file and file.filename.endswith('.csv'):
        filename = secure_filename(file.filename)
        filepath = os.path.join(user_folder, filename)
        print(f"Saving file to: {filepath}")
        
        try:
            file.save(filepath)
            print(f"File saved successfully to {filepath}")
            session.csv_filepath = filepath
            db.session.commit()
            print(f"Database updated for session {session_id} with csv_filepath: {filepath}")
            return jsonify({'message': 'File uploaded successfully', 'filename': filename}), 200
        except Exception as e:
            db.session.rollback()
            print(f"Error saving file or updating database: {str(e)}")
            return jsonify({'message': f'Error saving file or updating database: {str(e)}'}), 500
    else:
        print(f"Invalid file type received: {file.filename}")
        return jsonify({'message': 'Invalid file type. Only CSV allowed.'}), 400


@app.route('/ask', methods=['POST'])
@jwt_required()
def ask_chatbot():
    user_id = get_jwt_identity()
    data = request.json
    session_id = data.get('session_id')
    query = data.get('query')

    if not session_id or not query:
        return jsonify({'message': 'Session ID and query are required.'}), 400

    session = ChatSession.query.get(session_id)
    if not session or session.user_id != int(user_id):
        return jsonify({'message': 'Chat session not found or unauthorized.'}), 404

    if not session.csv_filepath:
        return jsonify({'message': 'Please upload a CSV file to this session first.'}), 400

    # Load the DataFrame
    try:
        df = pd.read_csv(session.csv_filepath)
    except Exception as e:
        return jsonify({'message': f'Error reading CSV file: {str(e)}'}), 500

    # Save user query to chat history
    chat_message = ChatHistory(session_id=session_id, message=query, sender='user')
    db.session.add(chat_message)
    db.session.commit()

    response_message = "I'm sorry, I don't understand that query. Please try a different query or refer to the list of supported commands."
    image_url = None

    # Initialize agent here, after df is loaded and before potential LLM use
    agent = None
    if llm:
        agent = create_agent(df)

    # Attempt to use LangChain agent for natural language queries
    if agent:
        try:
            # Use invoke instead of run to address deprecation warning
            llm_response = agent.invoke({"input": query})['output']
            # Clean up potential extra quotes or formatting from LLM
            llm_response = llm_response.strip("\n ")
            llm_response = llm_response.replace('```python', '').replace('```', '')
            response_message = llm_response # Assign LLM response to response_message

            # Attempt to format as a table if it looks like a DataFrame output
            if "pandas.core.frame.DataFrame" in response_message or "\n" in response_message and " " in response_message:
                try:
                    # Heuristic: if it's a string that looks like a table, try to re-parse and format
                    # This is a basic attempt; robust parsing might need more advanced logic
                    from io import StringIO
                    temp_df = pd.read_csv(StringIO(response_message), sep=r'\s{2,}', engine='python') # Try to read as space-separated
                    response_message = temp_df.to_html()
                except Exception:
                    pass # Fallback to plain text if table parsing fails

        except Exception as e:
            print(f"[ERROR] LangChain agent failed: {e}")
            response_message = "Sorry, I couldn’t understand that query using natural language processing. Falling back to rule-based queries."

    if not agent or "Sorry, I couldn’t understand that query using natural language processing." in response_message: # If LLM failed or not initialized, try rule-based
        # Rule-based queries
        query_lower = query.lower()
        # Helper to get column name, case-insensitively
        def get_column(col_name_query):
            matching_columns = [col for col in df.columns if col.lower() == col_name_query.lower()]
            return matching_columns[0] if matching_columns else None

        # Helper to save plot
        def save_plot(fig, user_id, plot_name):
            plot_dir = os.path.join(app.config['UPLOAD_FOLDER'], str(user_id), 'plots')
            if not os.path.exists(plot_dir):
                os.makedirs(plot_dir)
            plot_filename = f'{uuid.uuid4()}.png'
            plot_filepath = os.path.join(plot_dir, plot_filename)
            fig.savefig(plot_filepath)
            plt.close(fig)
            return os.path.join(str(user_id), 'plots', plot_filename) # Return relative path

        # Basic info queries
        if query_lower == 'columns':
            response_message = f"The columns in your CSV are: {', '.join(df.columns.tolist())}"
        elif query_lower == 'describe':
            description = df.describe().to_string()
            response_message = f"Descriptive statistics:\n{description}"
        elif query_lower == 'missing values':
            missing_values = df.isnull().sum()
            cols_with_missing = missing_values[missing_values > 0]
            if not cols_with_missing.empty:
                response_message = "Columns with missing values:\n"
                for col, count in cols_with_missing.items():
                    response_message += f"{col}: {count} missing\n"
                response_message += "You can use 'fill missing in <col> with <strategy>' to handle them."
            else:
                response_message = "No missing values found in your CSV."

        # Statistical queries
        elif query_lower.startswith('mean '):
            column_query = query_lower.replace('mean ', '').strip()
            column = get_column(column_query)
            if column:
                try:
                    mean_val = df[column].mean()
                    response_message = f"The mean of column '{column}' is: {mean_val}"
                except TypeError:
                    response_message = f"Cannot calculate mean for non-numeric column '{column}'."
            else:
                response_message = f"Column '{column_query}' not found."

        elif query_lower.startswith('median '):
            column_query = query_lower.replace('median ', '').strip()
            column = get_column(column_query)
            if column:
                try:
                    median_val = df[column].median()
                    response_message = f"The median of column '{column}' is: {median_val}"
                except TypeError:
                    response_message = f"Cannot calculate median for non-numeric column '{column}'."
            else:
                response_message = f"Column '{column_query}' not found."

        elif query_lower.startswith('mode '):
            column_query = query_lower.replace('mode ', '').strip()
            column = get_column(column_query)
            if column:
                try:
                    mode_val = df[column].mode().tolist()
                    response_message = f"The mode(s) of column '{column}' is/are: {mode_val}"
                except TypeError:
                    response_message = f"Cannot calculate mode for non-numeric column '{column}'."
            else:
                response_message = f"Column '{column_query}' not found."

        elif query_lower.startswith('std '):
            column_query = query_lower.replace('std ', '').strip()
            column = get_column(column_query)
            if column:
                try:
                    std_val = df[column].std()
                    response_message = f"The standard deviation of column '{column}' is: {std_val}"
                except TypeError:
                    response_message = f"Cannot calculate standard deviation for non-numeric column '{column}'."
            else:
                response_message = f"Column '{column_query}' not found."

        elif query_lower.startswith('variance '):
            column_query = query_lower.replace('variance ', '').strip()
            column = get_column(column_query)
            if column:
                try:
                    variance_val = df[column].var()
                    response_message = f"The variance of column '{column}' is: {variance_val}"
                except TypeError:
                    response_message = f"Cannot calculate variance for non-numeric column '{column}'."
            else:
                response_message = f"Column '{column_query}' not found."

        elif query_lower.startswith('count '):
            column_query = query_lower.replace('count ', '').strip()
            column = get_column(column_query)
            if column:
                count_val = df[column].count()
                response_message = f"The count of column '{column}' is: {count_val}"
            else:
                response_message = f"Column '{column_query}' not found."

        elif query_lower.startswith('sum '):
            column_query = query_lower.replace('sum ', '').strip()
            column = get_column(column_query)
            if column:
                try:
                    sum_val = df[column].sum()
                    response_message = f"The sum of column '{column}' is: {sum_val}"
                except TypeError:
                    response_message = f"Cannot calculate sum for non-numeric column '{column}'."
            else:
                response_message = f"Column '{column_query}' not found."

        # Missing value handling
        elif query_lower.startswith('fill missing in ') and ' with ' in query_lower:
            parts = query_lower.split(' with ')
            column_part = parts[0].replace('fill missing in ', '').strip()
            strategy = parts[1].strip()

            column = get_column(column_part)
            if not column:
                response_message = f"Column '{column_part}' not found."
            elif strategy not in ['mean', 'median', 'mode', 'drop']:
                response_message = "Invalid strategy. Please use mean, median, mode, or drop."
            else:
                if df[column].isnull().sum() == 0:
                    response_message = f"Column '{column}' has no missing values to fill."
                else:
                    original_missing = df[column].isnull().sum()
                    if strategy == 'drop':
                        df.dropna(subset=[column], inplace=True)
                        response_message = f"Dropped {original_missing} missing values from column '{column}'."
                    else:
                        try:
                            if strategy == 'mean':
                                fill_value = df[column].mean()
                            elif strategy == 'median':
                                fill_value = df[column].median()
                            elif strategy == 'mode':
                                fill_value = df[column].mode()[0] # .mode() can return multiple values, take the first
                            df[column].fillna(fill_value, inplace=True)
                            response_message = f"Filled {original_missing} missing values in column '{column}' with {strategy} ({fill_value})."
                        except TypeError:
                            response_message = f"Cannot fill missing values for non-numeric column '{column}' with {strategy} strategy."
                        except Exception as e:
                            response_message = f"Error filling missing values: {str(e)}"

        # Plotting functions
        elif query_lower.startswith('show histogram of '):
            column_query = query_lower.replace('show histogram of ', '').strip()
            column = get_column(column_query)
            if column:
                fig, ax = plt.subplots()
                sns.histplot(df[column], kde=True, ax=ax)
                ax.set_title(f'Histogram of {column}')
                ax.set_xlabel(column)
                ax.set_ylabel('Frequency')
                plot_url = save_plot(fig, user_id, f'histogram_{column}')
                response_message = f"Here is the histogram for {column}: {plot_url}"
                return jsonify({'answer': response_message, 'image_url': plot_url}), 200
            else:
                response_message = f"Column '{column_query}' not found for histogram."

        elif query_lower.startswith('show scatter plot of ') and ' vs ' in query_lower:
            parts = query_lower.replace('show scatter plot of ', '').split(' vs ')
            if len(parts) == 2:
                col1_query = parts[0].strip()
                col2_query = parts[1].strip()
                col1 = get_column(col1_query)
                col2 = get_column(col2_query)

                if col1 and col2:
                    # Check if both columns are numeric for a meaningful scatter plot
                    if pd.api.types.is_numeric_dtype(df[col1]) and pd.api.types.is_numeric_dtype(df[col2]):
                        fig, ax = plt.subplots()
                        sns.scatterplot(x=df[col1], y=df[col2], ax=ax)
                        ax.set_title(f'Scatter Plot of {col1} vs {col2}')
                        ax.set_xlabel(col1)
                        ax.set_ylabel(col2)
                        plot_url = save_plot(fig, user_id, f'scatterplot_{col1}_vs_{col2}')
                        response_message = f"Here is the scatter plot for {col1} vs {col2}: {plot_url}"
                        return jsonify({'answer': response_message, 'image_url': plot_url}), 200
                    else:
                        response_message = f"Scatter plot requires two numeric columns. Consider 'show bar plot of {col1} vs {col2}' if one is categorical, or 'show count plot of {col1}' for single categorical distributions."
                else:
                    response_message = f"One or both columns ('{col1_query}', '{col2_query}') not found for scatter plot."
            else:
                response_message = "Invalid scatter plot query. Please use 'show scatter plot of <col1> vs <col2>'."

        elif query_lower.startswith('show box plot of '):
            column_query = query_lower.replace('show box plot of ', '').strip()
            column = get_column(column_query)
            if column:
                fig, ax = plt.subplots()
                sns.boxplot(y=df[column], ax=ax)
                ax.set_title(f'Box Plot of {column}')
                ax.set_ylabel(column)
                plot_url = save_plot(fig, user_id, f'boxplot_{column}')
                response_message = f"Here is the box plot for {column}: {plot_url}"
                return jsonify({'answer': response_message, 'image_url': plot_url}), 200
            else:
                response_message = f"Column '{column_query}' not found for box plot."

        elif query_lower.startswith('show count plot of '):
            column_query = query_lower.replace('show count plot of ', '').strip()
            column = get_column(column_query)
            if column:
                fig, ax = plt.subplots()
                sns.countplot(y=df[column], ax=ax, order=df[column].value_counts().index)
                ax.set_title(f'Count Plot of {column}')
                ax.set_xlabel('Count')
                ax.set_ylabel(column)
                plot_url = save_plot(fig, user_id, f'countplot_{column}')
                response_message = f"Here is the count plot for {column}: {plot_url}"
                return jsonify({'answer': response_message, 'image_url': plot_url}), 200
            else:
                response_message = f"Column '{column_query}' not found for count plot."

        elif query_lower.startswith('show bar plot of ') and ' vs ' in query_lower:
            parts = query_lower.replace('show bar plot of ', '').split(' vs ')
            if len(parts) == 2:
                col1_query = parts[0].strip()
                col2_query = parts[1].strip()
                col1 = get_column(col1_query) # Categorical
                col2 = get_column(col2_query) # Numerical

                if col1 and col2:
                    # Bar plot is typically for a categorical vs a numerical column
                    if not pd.api.types.is_numeric_dtype(df[col1]) and pd.api.types.is_numeric_dtype(df[col2]):
                        fig, ax = plt.subplots()
                        sns.barplot(x=df[col1], y=df[col2], ax=ax, errorbar=None) # errorbar=None to hide confidence intervals
                        ax.set_title(f'Bar Plot of {col2} by {col1}')
                        ax.set_xlabel(col1)
                        ax.set_ylabel(col2)
                        plot_url = save_plot(fig, user_id, f'barplot_{col1}_vs_{col2}')
                        response_message = f"Here is the bar plot for {col2} by {col1}: {plot_url}"
                        return jsonify({'answer': response_message, 'image_url': plot_url}), 200
                    else:
                        response_message = f"Bar plot typically requires one categorical column and one numerical column. Please check your columns: {col1_query} and {col2_query}."
                else:
                    response_message = f"One or both columns ('{col1_query}', '{col2_query}') not found for bar plot."
            else:
                response_message = "Invalid bar plot query. Please use 'show bar plot of <col1> vs <col2>'."

    # After determining the response, save bot's message to chat history
    bot_chat_entry = ChatHistory(session_id=session.id, message=response_message, sender='bot')
    db.session.add(bot_chat_entry)
    db.session.commit()

    return jsonify({'answer': response_message}), 200

@app.route('/images/<path:filepath>')
def serve_image(filepath):
    # Ensure the filepath is relative to the UPLOAD_FOLDER
    full_path = os.path.join(app.config['UPLOAD_FOLDER'], filepath)
    # Prevent directory traversal attacks
    if not full_path.startswith(os.path.abspath(app.config['UPLOAD_FOLDER'])):
        abort(404)

    return send_from_directory(app.config['UPLOAD_FOLDER'], filepath)


@app.route('/chat_sessions', methods=['GET'])
@jwt_required()
def get_chat_sessions():
    user_id = get_jwt_identity()
    sessions = ChatSession.query.filter_by(user_id=user_id).order_by(ChatSession.created_at.desc()).all()
    
    session_list = []
    for session in sessions:
        session_list.append({
            'id': session.id,
            'name': session.name,
            'csv_filepath': session.csv_filepath,
            'created_at': session.created_at.isoformat()
        })
    return jsonify(session_list), 200

@app.route('/new_chat_session', methods=['POST'])
@jwt_required()
def create_new_chat_session():
    user_id = get_jwt_identity()
    data = request.get_json()
    session_name = data.get('name')

    if not session_name:
        return jsonify({'message': 'Session name is required'}), 400

    new_session = ChatSession(user_id=user_id, name=session_name)
    db.session.add(new_session)
    db.session.commit()

    return jsonify({'message': 'Chat session created successfully', 'session_id': new_session.id, 'name': new_session.name}), 201


@app.route('/history/<int:session_id>', methods=['GET'])
@jwt_required()
def get_chat_history(session_id):
    user_id = get_jwt_identity()
    
    session = ChatSession.query.get(session_id)
    if not session or session.user_id != int(user_id):
        return jsonify({'message': 'Chat session not found or does not belong to user.'}), 404

    history = ChatHistory.query.filter_by(session_id=session.id).order_by(ChatHistory.timestamp).all()
    
    chat_entries = []
    for entry in history:
        chat_entries.append({
            'sender': entry.sender,
            'message': entry.message,
            'timestamp': entry.timestamp.isoformat(),
            'image_url': entry.image_url
        })
    return jsonify(chat_entries), 200


if __name__ == '__main__':
    app.run(debug=True)
