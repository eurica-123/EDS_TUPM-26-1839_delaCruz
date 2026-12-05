# Step 1: Import necessary libraries and modules
import os
from flask import (Flask, render_template, redirect, url_for, request, flash,
                   send_from_directory)
from flask_login import (LoginManager, login_user, login_required,
                         logout_user, current_user)
from flask_wtf.csrf import CSRFProtect, CSRFError
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename
from dotenv import load_dotenv

# Step 2: Import forms, models and the research pipeline
from forms import RegisterForm, LoginForm, ProfileForm
from models import db, User
from analysis.errors import PipelineError
from analysis.pipeline import run_pipeline, load_cached_results

load_dotenv()

# Step 3: Initialize Flask app
app = Flask(__name__, instance_relative_config=True)

# Step 4: Configuration
app.config['SECRET_KEY'] = os.environ.get('SECRET_KEY')
if not app.config['SECRET_KEY']:
    raise RuntimeError("SECRET_KEY is not set. Copy .env.example to .env and set a value.")
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///' + os.path.join(app.instance_path, 'app.db')
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
app.config['UPLOAD_FOLDER'] = os.path.join(app.static_folder, 'uploads')
app.config['MAX_CONTENT_LENGTH'] = 2 * 1024 * 1024  # 2 MB upload limit
os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)

# Research outputs live OUTSIDE static/ so they are only served through a protected route
OUTPUT_DIR = os.path.join(app.root_path, 'outputs')

ALLOWED_EXTENSIONS = {'jpg', 'jpeg', 'png'}
ALLOWED_MIMETYPES = {'image/jpeg', 'image/png'}

# Step 5: Initialize extensions
db.init_app(app)
csrf = CSRFProtect(app)
login_manager = LoginManager(app)
login_manager.login_view = 'login'
login_manager.login_message = "Please sign in to view that page."


@login_manager.user_loader
def load_user(user_id):
    return db.session.get(User, int(user_id))


@app.template_filter('fmt')
def fmt(value, digits=2):
    """Format a number for display; None (an undefined statistic) is shown as 'undefined'."""
    if value is None:
        return 'undefined'
    try:
        return f"{value:.{int(digits)}f}"
    except (TypeError, ValueError):
        return str(value)


# Step 6: Routes
@app.route('/')
def home():
    return render_template('home.html')


@app.route('/about')
def about():
    return render_template('about.html')


@app.route('/register', methods=['GET', 'POST'])
def register():
    if current_user.is_authenticated:
        return redirect(url_for('dashboard'))
    form = RegisterForm()
    if form.validate_on_submit():
        email = form.email.data.lower()
        existing_user = User.query.filter_by(email=email).first()
        if existing_user:
            flash("Email already registered.")
            return redirect(url_for('register'))
        hashed_pw = generate_password_hash(form.password.data)
        user = User(email=email, password=hashed_pw)
        db.session.add(user)
        db.session.commit()
        flash("Registration successful! You can now sign in.")
        return redirect(url_for('login'))
    return render_template('register.html', form=form)


@app.route('/login', methods=['GET', 'POST'])
def login():
    if current_user.is_authenticated:
        return redirect(url_for('dashboard'))
    form = LoginForm()
    if form.validate_on_submit():
        user = User.query.filter_by(email=form.email.data.lower()).first()
        if user and check_password_hash(user.password, form.password.data):
            login_user(user)
            flash("Logged in successfully.")
            return redirect(url_for('dashboard'))
        flash("Invalid email or password.")
    return render_template('login.html', form=form)


@app.route('/logout', methods=['POST'])
@login_required
def logout():
    logout_user()
    return render_template('signed_out.html')


# Protected research pages (results come from the saved pipeline output)
@app.route('/dashboard')
@login_required
def dashboard():
    return render_template('dashboard.html', results=load_cached_results())


@app.route('/analysis', endpoint='analysis')
@login_required
def analysis_page():
    return render_template('analysis.html', results=load_cached_results())


@app.route('/run-analysis', methods=['POST'])
@login_required
def run_analysis():
    """Run the full pipeline. Expected problems are shown as readable messages."""
    try:
        results = run_pipeline()
        meta = results['meta']
        flash(f"Analysis complete in {meta['elapsed_s']} s: {meta['n_windows']} recovery windows "
              f"from {meta['n_participants']} participants.")
    except PipelineError as exc:
        app.logger.warning("Analysis failed: %s", exc)
        flash(f"Analysis failed: {exc}")
    except Exception:
        app.logger.exception("Unexpected error while running the analysis")
        flash("Analysis failed because of an unexpected error. Details are in the server log.")
    return redirect(url_for('dashboard'))


# Protected route for graphs, animations and tables saved in outputs/
@app.route('/outputs/<path:filename>')
@login_required
def outputs(filename):
    return send_from_directory(OUTPUT_DIR, filename)


# Profile management (kept from Activity 10)
@app.route('/profile', methods=['GET', 'POST'])
@login_required
def profile():
    form = ProfileForm()
    if form.validate_on_submit():
        current_user.display_name = form.display_name.data

        file = form.image.data
        if file and file.filename:
            ext = file.filename.rsplit('.', 1)[-1].lower() if '.' in file.filename else ''
            if ext not in ALLOWED_EXTENSIONS or file.mimetype not in ALLOWED_MIMETYPES:
                flash("Invalid file. Only .jpg, .jpeg and .png images are allowed.")
                return redirect(url_for('profile'))
            filename = secure_filename(f"user_{current_user.id}_{file.filename}")
            file.save(os.path.join(app.config['UPLOAD_FOLDER'], filename))
            current_user.image_filename = filename

        db.session.commit()
        flash("Profile updated successfully.")
        return redirect(url_for('profile'))

    if request.method == 'GET':
        form.display_name.data = current_user.display_name
    return render_template('profile.html', form=form, user=current_user)


# Readable error pages (no raw exception screens)
@app.errorhandler(404)
def not_found(e):
    return render_template('404.html'), 404


@app.errorhandler(413)
def too_large(e):
    flash("That file is too large (2 MB maximum).")
    return redirect(url_for('profile'))


@app.errorhandler(500)
def server_error(e):
    return render_template('500.html'), 500


@app.errorhandler(CSRFError)
def csrf_error(e):
    flash("Your session expired. Please try again.")
    return redirect(url_for('login'))


# Create the instance folder and an empty account database if they don't exist
os.makedirs(app.instance_path, exist_ok=True)
with app.app_context():
    db.create_all()

# Step 7: Run
if __name__ == '__main__':
    app.run(debug=os.environ.get('FLASK_DEBUG') == '1', port=1314)
