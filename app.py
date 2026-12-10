from flask import Flask, render_template, request, jsonify, session, redirect, url_for
from flask_socketio import SocketIO, emit
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from flask_wtf.csrf import CSRFProtect
import logging
from datetime import datetime
from config import Config
from modules.chat_handler import ChatHandler
from modules.network_tools import NetworkTools
from modules.system_commands import SystemCommands
from modules.os_detector import OSDetector
from modules.automated_diagnostics import AutomatedDiagnostics, DiagnosticCommand
from modules.password_manager import PasswordManager
from modules.failure_tracker import FailureTracker
from modules.command_validator import CommandValidator
from modules.output_analyzer import OutputAnalyzer
from modules.knowledge_base import KnowledgeBase
from modules.user_database import UserDatabase
from modules.proactive_scanner import ProactiveScanner
from modules.command_explainer import CommandExplainer
from modules.fix_orchestrator import FixOrchestrator
from modules.learned_fixes import LearnedFixesStore
from modules.os_profile import get_os_profile
from modules.command_translator import CommandTranslator
from modules.os_command_catalog import get_catalog_for_os, normalize_os_key
from modules.fix_planner import FixPlanner
import json

app = Flask(__name__)
from modules.local_guard import install_security, allowed_origins, resolve_secret_key
app.config['SECRET_KEY'] = resolve_secret_key(Config.SECRET_KEY)
app.config['SESSION_COOKIE_HTTPONLY'] = True
app.config['SESSION_COOKIE_SAMESITE'] = 'Strict'
install_security(app, port=Config.PORT)
app.config['MAX_CONTENT_LENGTH'] = 6 * 1024 * 1024  # hard cap on any request body

# Add custom Jinja2 date filter
@app.template_filter('date')
def date_filter(s, fmt='%B %d, %Y'):
    """Custom date filter for Jinja2 templates"""
    if s == "now":
        return datetime.now().strftime(fmt)
    if isinstance(s, str):
        try:
            dt = datetime.strptime(s, '%Y-%m-%d')
            return dt.strftime(fmt)
        except:
            return s
    if isinstance(s, datetime):
        return s.strftime(fmt)
    return s
app.config['WTF_CSRF_ENABLED'] = True
app.config['WTF_CSRF_TIME_LIMIT'] = None
socketio = SocketIO(app, cors_allowed_origins=allowed_origins(Config.PORT))

# Initialize CSRF protection
csrf = CSRFProtect(app)

# Initialize rate limiting
limiter = Limiter(
    app=app,
    key_func=get_remote_address,
    default_limits=["200 per day", "50 per hour"],
    storage_uri="memory://"
)

# Initialize modules
chat_handler = ChatHandler()

# New Pingpal interface (bubble / chat panel / full app) is the home page.
from modules import pp_api
pp_api.apply_profile(pp_api.load_profile())
_pp_blueprint = pp_api.create_blueprint(chat_handler)
csrf.exempt(_pp_blueprint)  # JSON API; protected by Host/Origin checks in local_guard
app.register_blueprint(_pp_blueprint)
pp_api.LAB_HANDLER = chat_handler
pp_api.start_reminder_watcher()
network_tools = NetworkTools()
system_commands = SystemCommands()
os_detector = OSDetector()
automated_diagnostics = AutomatedDiagnostics()
password_manager = PasswordManager()
failure_tracker = FailureTracker()
command_validator = CommandValidator()
output_analyzer = OutputAnalyzer()
user_database = UserDatabase()
proactive_scanner = ProactiveScanner()
fix_orchestrator = FixOrchestrator(
    system_commands, os_detector, network_tools, user_database
)
learned_fixes_store = LearnedFixesStore()
command_translator = CommandTranslator(system_commands=system_commands)
fix_planner = FixPlanner(learned_fixes=learned_fixes_store, system_commands=system_commands)
chat_handler.set_system_commands(system_commands)

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

VALID_OS_TYPES = {'windows': 'Windows', 'macos': 'macOS', 'darwin': 'macOS', 'linux': 'Linux'}


def _cloud_ai_allowed():
    """Paid cloud calls require explicit opt-in. Never silent."""
    return bool(Config.ALLOW_PAID_PROVIDER) and (Config.AI_PROVIDER or '').lower() in {
        'openai', 'gemini', 'groq', 'openrouter'
    }

def normalize_os_type(os_type=None):
    """Never trust client OS text like 'Detecting OS...'; use server detection instead."""
    if not os_type or not isinstance(os_type, str):
        return os_detector.detect_os()

    normalized = os_type.strip().lower()
    if not normalized or 'detect' in normalized or normalized == 'unknown':
        return os_detector.detect_os()

    for key, label in VALID_OS_TYPES.items():
        if key in normalized:
            return label

    return os_detector.detect_os()

def _map_result_error_code(result):
    """Map execution result to a structured error code."""
    if result.get('success'):
        return None
    if result.get('requires_password'):
        return 'REQUIRES_PASSWORD'
    if result.get('security_blocked'):
        return 'SECURITY_BLOCKED'
    err = (result.get('error') or '').lower()
    if 'not allowed' in err or 'blocked' in err:
        return 'COMMAND_UNAVAILABLE'
    if 'normalization' in err or 'translate' in err:
        return 'TRANSLATION_FAILED'
    return 'EXECUTION_FAILED'


def execute_command_common(command, description='', session_id=None, password=None, store_execution=True):
    """Single command execution path used by quick tools, GPT commands, and batches."""
    if not command or not isinstance(command, str):
        return {
            'success': False,
            'error': 'No command provided',
            'output': '',
            'error_code': 'INVALID_COMMAND',
        }

    if password and session_id and os_detector.is_macos():
        system_commands.password_manager.set_password(session_id, password)

    original_command = command.strip()
    translation = command_translator.translate(original_command, description)
    if not translation['valid']:
        return {
            'success': False,
            'error': translation.get('error_message') or translation.get('reason') or 'Command not allowed',
            'output': '',
            'command': original_command,
            'executed_command': translation.get('translated', original_command),
            'error_code': translation.get('error_code', 'COMMAND_UNAVAILABLE'),
            'os_type': os_detector.detect_os(),
        }

    normalized_command = translation['translated']

    problematic_check = command_validator.is_problematic_command(
        normalized_command, os_detector.detect_os()
    )
    substituted_from = None
    if problematic_check.get('is_problematic') and problematic_check.get('alternatives'):
        substituted_from = normalized_command
        normalized_command = system_commands._normalize_command_for_os(
            problematic_check['alternatives'][0]
        )
        logger.info(f"Using safer alternative for command: {substituted_from} -> {normalized_command}")

    require_sudo = system_commands._requires_sudo(normalized_command) if os_detector.is_macos() else False
    result = system_commands.execute_command(
        normalized_command,
        require_sudo=require_sudo,
        session_id=session_id
    )

    success = result.get('success', False)
    output_or_error = result.get('output', '') if success else (result.get('output', '') or result.get('error', ''))
    explanation = CommandExplainer.get_explanation(
        result.get('command', normalized_command),
        output_or_error,
        success,
        cleanup_summary=result.get('cleanup_summary')
    )

    if session_id:
        if success:
            failure_tracker.record_success(session_id, normalized_command)
        elif not result.get('requires_password'):
            failure_tracker.record_failure(session_id, normalized_command, result.get('error', ''))

        if store_execution:
            chat_handler.chat_database.store_command_execution(
                session_id,
                normalized_command,
                description,
                result.get('output', ''),
                result.get('error', ''),
                success
            )

    error_code = _map_result_error_code(result) if not success else None

    payload = {
        'success': success,
        'output': result.get('output', ''),
        'error': result.get('error', ''),
        'command': original_command,
        'executed_command': normalized_command,
        'normalized_command': result.get('normalized_command', normalized_command),
        'description': description,
        'requires_password': result.get('requires_password', False),
        'requires_sudo': result.get('requires_sudo', require_sudo),
        'return_code': result.get('return_code'),
        'security_blocked': result.get('security_blocked', False),
        'substituted_from': substituted_from or translation.get('translated_from'),
        'explanation': explanation,
        'error_code': error_code,
        'os_type': os_detector.detect_os(),
        'used_fallback': result.get('python_fallback', False),
        'ai_explanation_source': 'local_parser',
    }

    # When local AI is available, optionally add a conversational explanation.
    # Quick Tools always work; AI explanation is additive and never required.
    try:
        ai_explain = chat_handler.explain_quick_tool_result(
            command=normalized_command,
            result={**result, 'explanation': explanation},
            session_id=session_id,
        )
        payload['ai_explanation_source'] = ai_explain.get('explanation_source', 'local_parser')
        if ai_explain.get('text'):
            payload['ai_explanation'] = ai_explain['text']
            payload['ai_provider'] = ai_explain.get('provider')
            payload['ai_provider_source'] = ai_explain.get('source')
    except Exception as exc:
        logger.debug("Quick Tool AI explain skipped: %s", type(exc).__name__)

    return payload

def cleanup_old_sessions():
    """Clean up old sessions periodically"""
    try:
        chat_handler.chat_database.cleanup_old_sessions(days=30)
        logger.info("Cleaned up old sessions")
    except Exception as e:
        logger.error(f"Error cleaning up sessions: {str(e)}")

def cleanup_expired_passwords():
    """Clean up expired passwords periodically"""
    try:
        system_commands.password_manager.cleanup_expired()
        logger.info("Cleaned up expired passwords")
    except Exception as e:
        logger.error(f"Error cleaning up passwords: {str(e)}")

# Schedule cleanup every 24 hours
import threading
import time

def schedule_cleanup():
    """Schedule periodic cleanup of old sessions and passwords"""
    while True:
        time.sleep(24 * 60 * 60)  # 24 hours
        cleanup_old_sessions()
        cleanup_expired_passwords()

def schedule_password_cleanup():
    """Schedule periodic cleanup of expired passwords (every 5 minutes)"""
    while True:
        time.sleep(5 * 60)  # 5 minutes
        cleanup_expired_passwords()

# Start cleanup threads
cleanup_thread = threading.Thread(target=schedule_cleanup, daemon=True)
cleanup_thread.start()

password_cleanup_thread = threading.Thread(target=schedule_password_cleanup, daemon=True)
password_cleanup_thread.start()

@app.route('/classic')
def index():
    # The old dark landing page is retired; everything lives in the new light app.
    return redirect('/')

@app.route('/help')
def help_center():
    """Help center and FAQ page"""
    return render_template('help.html')

@app.route('/guide')
def user_guide():
    """User guide page"""
    return render_template('guide.html')

@app.route('/terms')
def terms():
    """Terms of Service page"""
    return render_template('terms.html')

@app.route('/privacy')
def privacy():
    """Privacy Policy page"""
    return render_template('privacy.html')

@app.route('/data-retention')
def data_retention():
    """Data Retention Policy page"""
    return render_template('data_retention.html')

@app.route('/demo')
def demo():
    """Demo page showing how Pingpal fixes issues (no login required)"""
    return render_template('demo.html')

@app.route('/api/onboarding/complete', methods=['POST'])
@csrf.exempt  # Exempt from CSRF for JSON API endpoint
def complete_onboarding():
    """Mark onboarding as complete"""
    if 'user_id' not in session:
        return jsonify({'success': False, 'error': 'Not authenticated'}), 401
    
    try:
        success = user_database.mark_onboarding_complete(session['user_id'])
        if success:
            logger.info(f"Onboarding marked complete for user {session['user_id']}")
            return jsonify({'success': True})
        else:
            logger.error(f"Failed to mark onboarding complete for user {session['user_id']}")
            return jsonify({'success': False, 'error': 'Failed to mark onboarding complete'}), 500
    except Exception as e:
        logger.error(f"Error completing onboarding: {str(e)}")
        import traceback
        logger.error(traceback.format_exc())
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/chat')
def chat():
    # The old chat page is retired: everything lives in the main Pingpal window now.
    return redirect('/')

def _old_chat_page():
    # Testing mode: let users enter the chatbot without creating an account.
    needs_onboarding = False
    return render_template(
        'chat.html',
        needs_onboarding=needs_onboarding,
        current_os=os_detector.detect_os()
    )

@app.route('/api/knowledge-base/search', methods=['POST'])
@csrf.exempt
def search_knowledge_base():
    """Search knowledge base for similar issues"""
    try:
        data = request.get_json()
        user_message = data.get('message', '')
        
        if not user_message:
            return jsonify({'error': 'No message provided'}), 400
        
        similar_issues = KnowledgeBase.find_similar_issues(user_message)
        
        return jsonify({
            'success': True,
            'matches': similar_issues
        })
    except Exception as e:
        logger.error(f"Error searching knowledge base: {str(e)}")
        return jsonify({'error': str(e)}), 500

@app.route('/api/knowledge-base/issue/<path:issue_key>', methods=['GET'])
def get_issue_info(issue_key):
    """Get detailed information about a specific issue"""
    try:
        os_type = request.args.get('os_type', 'windows')
        intent_type = request.args.get('intent', 'fix')
        
        issue_info = KnowledgeBase.get_issue_info(issue_key)
        if not issue_info:
            return jsonify({'error': 'Issue not found'}), 404
        
        commands = KnowledgeBase.get_commands_for_issue(issue_key, os_type, intent_type)
        
        return jsonify({
            'success': True,
            'issue': issue_key,
            'info': issue_info,
            'commands': commands
        })
    except Exception as e:
        logger.error(f"Error getting issue info: {str(e)}")
        return jsonify({'error': str(e)}), 500

@app.route('/api/system-info')
def get_system_info():
    request_id = f"sys-{datetime.now().strftime('%H%M%S%f')}"
    try:
        profile = get_os_profile(os_detector)
        system_info = system_commands.get_system_info()
        payload = {
            'os_type': profile['os_type'],
            'os_key': profile['os_key'],
            'catalog_key': profile['catalog_key'],
            'system_info': system_info,
            'quick_actions': profile['quick_actions'],
            'capabilities': profile['capabilities'],
            'shell': profile['shell'],
            'request_id': request_id,
        }
        logger.info(
            "[%s] system-info RESPONSE: os=%s quick_actions=%d",
            request_id, profile['os_type'], len(profile['quick_actions'])
        )
        return jsonify(payload)
    except Exception as e:
        logger.error("[%s] system-info EXCEPTION: %s", request_id, str(e))
        import traceback
        logger.error("[%s] system-info TRACEBACK:\n%s", request_id, traceback.format_exc())
        return jsonify({'error': str(e), 'request_id': request_id, 'exception_type': type(e).__name__}), 500


@app.route('/api/commands/catalog')
def get_commands_catalog():
    """Return the full OS-specific command catalog for the host machine."""
    try:
        catalog_key = normalize_os_key(os_detector.system)
        return jsonify({
            'success': True,
            'os_type': os_detector.detect_os(),
            'os_key': os_detector.system,
            'catalog_key': catalog_key,
            'catalog': get_catalog_for_os(catalog_key),
            'quick_actions': get_os_profile(os_detector)['quick_actions'],
        })
    except Exception as e:
        logger.error(f"Error getting command catalog: {str(e)}")
        return jsonify({'success': False, 'error': str(e)}), 500


@app.route('/api/fix/plan', methods=['POST'])
@csrf.exempt
def plan_fix_endpoint():
    """Plan OS-aware fix commands from issue description."""
    try:
        data = request.get_json() or {}
        user_message = data.get('message', '').strip()
        if not user_message:
            return jsonify({'success': False, 'error': 'No message provided'}), 400

        os_type = normalize_os_type(data.get('os_type'))
        intent_type = data.get('intent', 'fix')
        plan = fix_planner.plan_fix(user_message, os_type, intent_type=intent_type)
        return jsonify({'success': True, **plan})
    except Exception as e:
        logger.error(f"Error planning fix: {str(e)}")
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/api/upload-image', methods=['POST'])
@limiter.limit("20 per minute")
@csrf.exempt
def upload_image_endpoint():
    """Accept one image (PNG/JPEG/GIF/WebP) after strict validation."""
    from modules import image_upload
    file = request.files.get('image')
    if file is None:
        return jsonify({'success': False, 'error': 'No image was sent.'}), 400
    data = file.read(image_upload.MAX_BYTES + 1)
    result = image_upload.save_image(data)
    return jsonify(result), (200 if result.get('success') else 400)


@app.route('/api/uploads/<image_id>')
def serve_uploaded_image(image_id):
    from flask import send_file
    from modules import image_upload
    found = image_upload.find_image(image_id)
    if not found:
        return jsonify({'error': 'Not found'}), 404
    path, media = found
    return send_file(path, mimetype=media, max_age=0)


@app.route('/api/chat', methods=['POST'])
@csrf.exempt
def chat_endpoint():
    try:
        data = request.get_json()
        user_message = data.get('message', '')
        session_id = data.get('session_id', None)
        os_type = normalize_os_type(data.get('os_type'))
        
        # Get user's plan info if authenticated
        user_plan = None
        if 'user_id' in session:
            subscription = user_database.get_user_subscription(session['user_id'])
            if subscription:
                user_plan = subscription.get('plan_name')
        
        if session_id and data.get('image_ids'):
            chat_handler.attach_images(session_id, data.get('image_ids'))
        result = chat_handler.process_message(user_message, os_type, session_id, user_plan=user_plan)
        return jsonify(result)
    except Exception as e:
        logger.error(f"Error in chat endpoint: {str(e)}")
        return jsonify({'error': 'Something went wrong. Please try again.'}), 500


@app.route('/api/chat/stream', methods=['POST'])
@csrf.exempt
def chat_stream_endpoint():
    """Server-sent events for progressive local AI replies."""
    data = request.get_json(silent=True) or {}
    user_message = data.get('message', '')
    session_id = data.get('session_id', None)
    os_type = normalize_os_type(data.get('os_type'))
    user_plan = None
    if 'user_id' in session:
        subscription = user_database.get_user_subscription(session['user_id'])
        if subscription:
            user_plan = subscription.get('plan_name')
    if session_id and data.get('image_ids'):
        chat_handler.attach_images(session_id, data.get('image_ids'))

    def generate():
        import json as _json
        try:
            for event in chat_handler.process_message_stream(
                user_message, os_type, session_id, user_plan=user_plan
            ):
                yield f"data: {_json.dumps(event, default=str)}\n\n"
        except Exception as exc:
            logger.exception("chat stream failed")
            yield f"data: {_json.dumps({'type': 'error', 'message': 'Something went wrong. Please try again.'})}\n\n"

    return app.response_class(
        generate(),
        mimetype='text/event-stream',
        headers={
            'Cache-Control': 'no-cache',
            'X-Accel-Buffering': 'no',
        },
    )

@app.route('/api/execute-command', methods=['POST'])
@csrf.exempt  # Exempt from CSRF for JSON API endpoint
def execute_system_command():
    request_id = f"cmd-{datetime.now().strftime('%H%M%S%f')}"
    try:
        data = request.get_json()
        logger.info(
            "[%s] execute-command REQUEST: method=%s path=%s content_type=%s origin=%s remote=%s data=%s",
            request_id,
            request.method,
            request.path,
            request.content_type,
            request.headers.get('Origin'),
            request.remote_addr,
            data,
        )
        logger.info("[%s] execute-command RAW BODY: %r", request_id, request.get_data(as_text=True))
        if not data:
            logger.warning("[%s] execute-command REJECT: invalid request data (no JSON body)", request_id)
            return jsonify({'success': False, 'error': 'Invalid request data', 'request_id': request_id}), 400

        command = data.get('command', '')
        logger.info(
            "[%s] execute-command PREFLIGHT: command=%r session_id=%s os=%s",
            request_id, command, data.get('session_id'), os_detector.detect_os()
        )

        result = execute_command_common(
            command=command,
            description=data.get('description', ''),
            session_id=data.get('session_id'),
            password=data.get('password'),
            store_execution=True
        )
        result['request_id'] = request_id
        status_code = 400 if result.get('error') == 'No command provided' else 200
        logger.info(
            "[%s] execute-command RESPONSE: status=%s success=%s error_code=%s executed=%r error=%r",
            request_id, status_code, result.get('success'), result.get('error_code'),
            result.get('executed_command'), (result.get('error') or '')[:200]
        )
        return jsonify(result), status_code
    except Exception as e:
        logger.error("[%s] execute-command EXCEPTION: %s", request_id, str(e))
        import traceback
        logger.error("[%s] execute-command TRACEBACK:\n%s", request_id, traceback.format_exc())
        return jsonify({'success': False, 'error': str(e), 'request_id': request_id, 'exception_type': type(e).__name__}), 500

@app.route('/api/set-password', methods=['POST'])
@csrf.exempt
def set_sudo_password():
    """Set sudo password for macOS commands (session-based)"""
    try:
        data = request.get_json()
        password = data.get('password', '')
        session_id = data.get('session_id', None)
        
        if not password:
            return jsonify({'error': 'No password provided'}), 400
        
        if not session_id:
            return jsonify({'error': 'Session ID required'}), 400
        
        if not os_detector.is_macos():
            return jsonify({'error': 'Password setting is only available on macOS'}), 400
        
        # Validate password by testing with a safe command
        test_result = system_commands.execute_command('echo test', require_sudo=False, session_id=session_id)
        
        # Set password in password manager
        success = system_commands.password_manager.set_password(session_id, password)
        
        if success:
            return jsonify({
                'success': True, 
                'message': 'Password set successfully for this session',
                'expires_in': 300  # 5 minutes
            })
        else:
            return jsonify({'error': 'Failed to set password'}), 500
    except Exception as e:
        logger.error(f"Error setting password: {str(e)}")
        return jsonify({'error': str(e)}), 500

@app.route('/api/cache/clear', methods=['POST'])
@csrf.exempt
def clear_cache():
    """Clear the command cache"""
    try:
        system_commands.clear_cache()
        return jsonify({'success': True, 'message': 'Cache cleared successfully'})
    except Exception as e:
        logger.error(f"Error clearing cache: {str(e)}")
        return jsonify({'error': str(e)}), 500

@app.route('/api/cache/stats')
def get_cache_stats():
    """Get cache statistics"""
    try:
        stats = system_commands.get_cache_stats()
        return jsonify(stats)
    except Exception as e:
        logger.error(f"Error getting cache stats: {str(e)}")
        return jsonify({'error': str(e)}), 500

@app.route('/api/session/create', methods=['POST'])
@csrf.exempt
def create_session():
    """Create a new chat session"""
    try:
        data = request.get_json()
        os_type = data.get('os_type', os_detector.detect_os())
        
        # Generate session ID
        import uuid
        session_id = str(uuid.uuid4())
        
        # Create session in database
        chat_handler.chat_database.create_session(session_id, os_type)
        
        return jsonify({
            'session_id': session_id,
            'os_type': os_type,
            'message': 'Session created successfully'
        })
    except Exception as e:
        logger.error(f"Error creating session: {str(e)}")
        return jsonify({'error': str(e)}), 500

@app.route('/api/session/<session_id>/history')
def get_session_history(session_id):
    """Get conversation history for a session"""
    try:
        history = chat_handler.chat_database.get_conversation_history(session_id, limit=20)
        session_info = chat_handler.chat_database.get_session_info(session_id)
        
        return jsonify({
            'session_info': session_info,
            'history': history
        })
    except Exception as e:
        logger.error(f"Error getting session history: {str(e)}")
        return jsonify({'error': str(e)}), 500

@app.route('/api/session/stats')
def get_session_stats():
    """Get session statistics"""
    try:
        stats = chat_handler.chat_database.get_session_stats()
        return jsonify(stats)
    except Exception as e:
        logger.error(f"Error getting session stats: {str(e)}")
        return jsonify({'error': str(e)}), 500

@app.route('/api/network-test')
def network_test():
    try:
        results = network_tools.run_basic_diagnostics()
        return jsonify(results)
    except Exception as e:
        logger.error(f"Error in network test: {str(e)}")
        return jsonify({'error': str(e)}), 500

@app.route('/api/network/status')
def check_network_status():
    """Check internet connectivity status"""
    try:
        connectivity = network_tools.run_connectivity_check()
        ai_status = network_tools.check_ai_service_status()
        user_status = network_tools.resolve_user_connectivity_message(connectivity, ai_status)

        logger.info(
            "Network status check: internet=%s (%s), ai=%s (%s), user_reason=%s",
            connectivity.get('internet_available'),
            connectivity.get('summary'),
            ai_status.get('success'),
            ai_status.get('detail'),
            user_status.get('reason'),
        )

        return jsonify({
            'internet_available': connectivity.get('internet_available', False),
            'dns_working': connectivity.get('checks', {}).get('dns_google_com', {}).get('success', False),
            'status': 'connected' if connectivity.get('internet_available') else 'disconnected',
            'connectivity': connectivity,
            'ai_service_available': ai_status.get('success', False),
            'ai_service': ai_status,
            'user_reason': user_status.get('reason'),
            'user_message': user_status.get('message'),
        })
    except Exception as e:
        logger.error(f"Error checking network status: {str(e)}")
        return jsonify({'error': str(e)}), 500

@app.route('/api/network/fallback-commands')
def get_network_fallback_commands():
    """Get fallback commands for network issues"""
    try:
        os_type = os_detector.detect_os()
        fallback_data = network_tools.get_network_fallback_commands(os_type)
        
        return jsonify({
            'os_type': os_type,
            'commands': fallback_data['diagnostic_commands'],
            'troubleshooting_steps': fallback_data['troubleshooting_steps']
        })
    except Exception as e:
        logger.error(f"Error getting fallback commands: {str(e)}")
        return jsonify({'error': str(e)}), 500

@app.route('/api/diagnostics/suggest', methods=['POST'])
@csrf.exempt
def suggest_diagnostics():
    """Get suggested diagnostics based on user message"""
    try:
        data = request.get_json()
        user_message = data.get('message', '')
        
        if not user_message:
            return jsonify({'error': 'No message provided'}), 400
        
        # Categorize the issue
        issue_category = automated_diagnostics.categorize_user_issue(user_message)
        
        # Get suggested diagnostics
        suggestions = automated_diagnostics.get_suggested_diagnostics(issue_category)
        
        # Convert to serializable format
        diagnostic_list = []
        for cmd in suggestions:
            diagnostic_list.append({
                'name': cmd.name,
                'description': cmd.description,
                'command': cmd.command,
                'category': cmd.category,
                'risk_level': cmd.risk_level
            })
        
        return jsonify({
            'issue_category': issue_category,
            'suggestions': diagnostic_list
        })
    except Exception as e:
        logger.error(f"Error suggesting diagnostics: {str(e)}")
        return jsonify({'error': str(e)}), 500

@app.route('/api/diagnostics/execute', methods=['POST'])
@csrf.exempt
def execute_diagnostic():
    """Execute a diagnostic command with user permission"""
    try:
        data = request.get_json()
        command_name = data.get('command_name', '')
        command_text = data.get('command', '')
        password = data.get('password', None)
        session_id = data.get('session_id')
        
        if not command_text:
            return jsonify({'error': 'No command provided'}), 400
        
        result = execute_command_common(
            command=command_text,
            description=command_name,
            session_id=session_id,
            password=password,
            store_execution=True
        )

        return jsonify({
            'success': result.get('success', False),
            'output': result.get('output', ''),
            'error': result.get('error', ''),
            'command_name': command_name,
            'command': result.get('executed_command', command_text),
            'requested_command': command_text,
            'requires_password': result.get('requires_password', False),
            'return_code': result.get('return_code')
        })
    except Exception as e:
        logger.error(f"Error executing diagnostic: {str(e)}")
        return jsonify({'error': str(e)}), 500

@app.route('/api/diagnostics/available')
def get_available_diagnostics():
    """Get all available diagnostic commands"""
    try:
        all_commands = {}
        for category, commands in automated_diagnostics.diagnostic_commands.items():
            all_commands[category] = []
            for cmd in commands:
                all_commands[category].append({
                    'name': cmd.name,
                    'description': cmd.description,
                    'command': cmd.command,
                    'category': cmd.category,
                    'risk_level': cmd.risk_level
                })
        
        return jsonify(all_commands)
    except Exception as e:
        logger.error(f"Error getting available diagnostics: {str(e)}")
        return jsonify({'error': str(e)}), 500

@app.route('/api/command/execute', methods=['POST'])
@csrf.exempt
def execute_gpt_command():
    """Execute a command suggested by GPT-4o"""
    try:
        data = request.get_json()
        if not data:
            return jsonify({'success': False, 'error': 'Invalid request data'}), 400

        result = execute_command_common(
            command=data.get('command', ''),
            description=data.get('description', ''),
            session_id=data.get('session_id'),
            password=data.get('password'),
            store_execution=True
        )
        status_code = 400 if result.get('error') == 'No command provided' else 200
        return jsonify(result), status_code
        
    except Exception as e:
        logger.error(f"Error executing command: {str(e)}")
        return jsonify({'error': f'Error executing command: {str(e)}'}), 500

@app.route('/api/commands/execute-batch', methods=['POST'])
@csrf.exempt  # Exempt from CSRF for JSON API endpoint
def execute_batch_commands():
    """Execute multiple commands in sequence with progress tracking"""
    try:
        data = request.get_json()
        if not data:
            return jsonify({'error': 'Invalid request data'}), 400
        
        commands = data.get('commands', [])  # Array of {command, description}
        session_id = data.get('session_id')
        password = data.get('password', None)
        
        if not commands or not isinstance(commands, list):
            return jsonify({'error': 'No commands provided or invalid format'}), 400
        
        results = []
        overall_success = True
        
        for idx, cmd_data in enumerate(commands):
            command = cmd_data.get('command', '')
            description = cmd_data.get('description', '')
            
            if not command:
                results.append({
                    'command': command,
                    'description': description,
                    'success': False,
                    'error': 'Empty command',
                    'output': ''
                })
                overall_success = False
                continue

            result = execute_command_common(
                command=command,
                description=description,
                session_id=session_id,
                password=password,
                store_execution=True
            )
            success = result.get('success', False)
            
            results.append({
                'command': command,
                'executed_command': result.get('executed_command', command),
                'description': description,
                'success': success,
                'output': result.get('output', ''),
                'error': result.get('error', ''),
                'requires_password': result.get('requires_password', False),
                'explanation': result.get('explanation'),
                'index': idx
            })
            
            if not result.get('success', False):
                overall_success = False
            
            # If password required, stop and return
            if result.get('requires_password'):
                return jsonify({
                    'success': False,
                    'error': 'Sudo password required',
                    'requires_password': True,
                    'completed_commands': results,
                    'failed_at_index': idx
                })
        
        return jsonify({
            'success': overall_success,
            'results': results,
            'total_commands': len(commands),
            'successful_commands': sum(1 for r in results if r.get('success')),
            'failed_commands': sum(1 for r in results if not r.get('success'))
        })
        
    except Exception as e:
        logger.error(f"Error executing batch commands: {str(e)}")
        return jsonify({'error': str(e)}), 500

@app.route('/api/commands/auto-fix', methods=['POST'])
@csrf.exempt  # Exempt from CSRF for JSON API endpoint
def auto_fix_workflow():
    """Complete auto-fix workflow: execute commands, analyze results, retry if needed"""
    try:
        data = request.get_json()
        commands = data.get('commands', [])
        user_message = data.get('user_message', '')
        session_id = data.get('session_id')
        password = data.get('password', None)
        
        if not commands:
            return jsonify({'error': 'No commands provided'}), 400
        
        # Execute all commands
        execution_results = []
        for cmd_data in commands:
            command = cmd_data.get('command', '')
            description = cmd_data.get('description', '')
            result = execute_command_common(
                command=command,
                description=description,
                session_id=session_id,
                password=password,
                store_execution=True
            )
            success = result.get('success', False)
            output = result.get('output', '')
            error = result.get('error', '')
            executed_command = result.get('executed_command', command)
            
            # If this is a network fix command and it succeeded, analyze connectivity
            is_network_fix = any(network_cmd in executed_command.lower() for network_cmd in ['dscacheutil', 'killall', 'ifconfig', 'networksetup', 'ipconfig', 'netsh', 'flushdns'])
            if is_network_fix and success:
                # Analyze output to see if internet is now working
                network_analysis = output_analyzer.analyze_network_status(executed_command, output, error, success)
                if network_analysis.get('has_internet'):
                    # Re-check actual connectivity
                    actual_connectivity = network_tools.check_internet_connectivity()
                    logger.info(f"Network fix command succeeded. Re-checked connectivity: {actual_connectivity}")
                    if actual_connectivity:
                        # Update result to indicate connectivity restored
                        result['connectivity_restored'] = True
                        result['connectivity_analysis'] = network_analysis
            execution_results.append({
                'command': executed_command,
                'requested_command': command,
                'description': description,
                'result': result
            })
        
        # Import summary generator
        try:
            from modules.summary_generator import SummaryGenerator
            from modules.root_cause_analyzer import RootCauseAnalyzer
            
            # Perform root cause analysis to get issue category
            try:
                root_cause_analysis = RootCauseAnalyzer.analyze_root_cause(user_message, os_detector.detect_os())
                issue_category = root_cause_analysis.get('issue_category', 'general')
                root_causes = root_cause_analysis.get('root_causes', [])
            except Exception as e:
                logger.error(f"Error in root cause analysis: {str(e)}")
                issue_category = 'general'
                root_causes = []
            
            # Generate user-friendly summary
            try:
                fix_summary = SummaryGenerator.generate_fix_summary(
                    issue_category=issue_category,
                    commands_executed=commands,
                    execution_results=execution_results,
                    root_causes=root_causes
                )
            except Exception as e:
                logger.error(f"Error generating fix summary: {str(e)}")
                import traceback
                logger.error(traceback.format_exc())
                fix_summary = None
        except ImportError as e:
            logger.error(f"Error importing summary modules: {str(e)}")
            fix_summary = None
            issue_category = 'general'
            root_causes = []
        context = {
            'user_message': user_message,
            'commands_executed': execution_results,
            'os_type': os_detector.detect_os()
        }
        
        # Get analysis from GPT
        analysis_prompt = f"""Analyze the command execution results and determine if the issue is fixed.

User's Issue: {user_message}
OS: {context['os_type']}
Issue Category: {issue_category}

Commands Executed:
"""
        for idx, exec_result in enumerate(execution_results):
            analysis_prompt += f"\n{idx + 1}. {exec_result['description']}\n"
            analysis_prompt += f"   Command: {exec_result['command']}\n"
            analysis_prompt += f"   Success: {exec_result['result'].get('success', False)}\n"
            if exec_result['result'].get('output'):
                analysis_prompt += f"   Output: {exec_result['result']['output'][:500]}\n"
            if exec_result['result'].get('error'):
                analysis_prompt += f"   Error: {exec_result['result']['error']}\n"
            if exec_result['result'].get('connectivity_restored'):
                analysis_prompt += f"   ⚠️ CONNECTIVITY RESTORED: Internet connection was fixed by this command!\n"
        
        # Check if any network commands restored connectivity
        connectivity_restored = any(
            r.get('result', {}).get('connectivity_restored', False) 
            for r in execution_results
        )
        if connectivity_restored:
            analysis_prompt += "\n\n**🚨 CRITICAL: Network connectivity was RESTORED by the fix commands!**\n"
            analysis_prompt += "The user's internet is now WORKING. DO NOT say 'No Internet Connection' or 'internet is not working'.\n"
            analysis_prompt += "Say something positive like: 'Your internet connection has been fixed!' or 'Internet is now working!' or 'Connection restored successfully!'\n"
            analysis_prompt += "NEVER contradict this - the commands succeeded and connectivity was restored.\n"
        
        analysis_prompt += "\n\nRespond in JSON format:\n"
        analysis_prompt += '{\n'
        analysis_prompt += '  "issue_fixed": true/false,\n'
        analysis_prompt += '  "confidence": "high/medium/low",\n'
        analysis_prompt += '  "summary": "Brief technical summary",\n'
        analysis_prompt += '  "next_steps": ["step1", "step2"],\n'
        analysis_prompt += '  "needs_retry": true/false,\n'
        analysis_prompt += '  "retry_commands": [{"command": "...", "description": "..."}]\n'
        analysis_prompt += '}'
        
        try:
            import openai
            if not _cloud_ai_allowed():
                raise RuntimeError('paid_cloud_blocked')
            client = openai.OpenAI(api_key=Config.OPENAI_API_KEY)
            
            # Ensure the prompt explicitly requests JSON
            analysis_prompt_with_json = analysis_prompt + "\n\nIMPORTANT: You MUST respond with ONLY valid JSON. No additional text before or after the JSON object."
            
            response = client.chat.completions.create(
                model=Config.OPENAI_MODEL,
                messages=[
                    {"role": "system", "content": "You are an IT support specialist analyzing command execution results. You MUST respond with valid JSON only."},
                    {"role": "user", "content": analysis_prompt_with_json}
                ],
                max_tokens=500,
                temperature=0.3,
                response_format={"type": "json_object"}
            )
            
            response_content = response.choices[0].message.content.strip()
            
            # Try to extract JSON if there's extra text
            if response_content.startswith('```json'):
                response_content = response_content.replace('```json', '').replace('```', '').strip()
            elif response_content.startswith('```'):
                response_content = response_content.replace('```', '').strip()
            
            try:
                analysis = json.loads(response_content)
            except json.JSONDecodeError as json_err:
                logger.error(f"Failed to parse GPT response as JSON: {str(json_err)}")
                logger.error(f"Response content: {response_content[:500]}")
                # Fallback to basic analysis
                all_success = all(r['result'].get('success', False) for r in execution_results)
                some_success = any(r['result'].get('success', False) for r in execution_results)
                
                if all_success:
                    analysis = {
                        'issue_fixed': True,
                        'confidence': 'medium',
                        'summary': 'All commands executed successfully. The issue should be resolved.',
                        'next_steps': ['Verify that the issue is fixed', 'Test the functionality'],
                        'needs_retry': False,
                        'retry_commands': []
                    }
                elif some_success:
                    analysis = {
                        'issue_fixed': False,
                        'confidence': 'low',
                        'summary': 'Some commands succeeded, but not all. The issue may be partially fixed.',
                        'next_steps': ['Check if the issue is resolved', 'Try the remaining steps manually if needed'],
                        'needs_retry': True,
                        'retry_commands': []
                    }
                else:
                    analysis = {
                        'issue_fixed': False,
                        'confidence': 'low',
                        'summary': 'Commands executed but encountered errors. Manual troubleshooting may be needed.',
                        'next_steps': ['Check the error messages above', 'Try alternative solutions'],
                        'needs_retry': True,
                        'retry_commands': []
                    }
        except Exception as e:
            logger.error(f"Error analyzing results with GPT: {str(e)}")
            import traceback
            logger.error(traceback.format_exc())
            # Fallback analysis - determine success based on command results
            all_success = all(r['result'].get('success', False) for r in execution_results)
            some_success = any(r['result'].get('success', False) for r in execution_results)
            
            # Generate a basic summary without GPT
            if all_success:
                analysis = {
                    'issue_fixed': True,
                    'confidence': 'medium',
                    'summary': 'All commands executed successfully. The issue should be resolved.',
                    'next_steps': ['Verify that the issue is fixed', 'Test the functionality'],
                    'needs_retry': False,
                    'retry_commands': []
                }
            elif some_success:
                analysis = {
                    'issue_fixed': False,
                    'confidence': 'low',
                    'summary': 'Some commands succeeded, but not all. The issue may be partially fixed.',
                    'next_steps': ['Check if the issue is resolved', 'Try the remaining steps manually if needed'],
                    'needs_retry': True,
                    'retry_commands': []
                }
            else:
                analysis = {
                    'issue_fixed': False,
                    'confidence': 'low',
                    'summary': 'Commands executed but encountered errors. Manual troubleshooting may be needed.',
                    'next_steps': ['Check the error messages above', 'Try alternative solutions'],
                    'needs_retry': True,
                    'retry_commands': []
                }
        
        # Add user-friendly summary to analysis
        if fix_summary:
            try:
                analysis['user_friendly_summary'] = fix_summary
                analysis['formatted_summary_html'] = SummaryGenerator.format_summary_for_display(fix_summary)
            except Exception as e:
                logger.error(f"Error formatting summary HTML: {str(e)}")
                import traceback
                logger.error(traceback.format_exc())
                analysis['user_friendly_summary'] = fix_summary
                analysis['formatted_summary_html'] = None
        
        response_data = {
            'success': True,
            'execution_results': execution_results,
            'analysis': analysis,
            'requires_password': any(r['result'].get('requires_password', False) for r in execution_results)
        }

        # Record fix in user history and learned fixes store
        user_id = session.get('user_id') if session else None
        if user_id:
            cmds_str = json.dumps([
                {'command': r['command'], 'success': r['result'].get('success', False)}
                for r in execution_results
            ])
            user_database.add_fix_to_history(
                user_id,
                session_id or 'unknown',
                user_message[:500],
                cmds_str,
                analysis.get('issue_fixed', False),
            )
        try:
            learned_fixes_store.record_outcome(
                issue_category,
                user_message,
                os_detector.detect_os(),
                [{'command': c.get('command'), 'description': c.get('description', '')} for c in commands],
                analysis.get('issue_fixed', False),
            )
        except Exception as learn_err:
            logger.error(f"Error recording learned fix: {learn_err}")
        
        # Add summaries if available
        if fix_summary:
            response_data['user_friendly_summary'] = fix_summary
            try:
                response_data['formatted_summary_html'] = SummaryGenerator.format_summary_for_display(fix_summary)
            except Exception as e:
                logger.error(f"Error generating formatted summary: {str(e)}")
                response_data['formatted_summary_html'] = None
        
        return jsonify(response_data)
        
    except Exception as e:
        logger.error(f"Error in auto-fix workflow: {str(e)}")
        return jsonify({'error': str(e)}), 500


@app.route('/api/fix/propose', methods=['POST'])
@csrf.exempt
def fix_propose():
    """Diagnose issue and propose fix — requires user approval before execution."""
    try:
        data = request.get_json()
        user_message = data.get('user_message', '')
        commands = data.get('commands', [])
        session_id = data.get('session_id')

        if not user_message and not commands:
            return jsonify({'error': 'Issue description or commands required'}), 400

        proposal = fix_orchestrator.propose_fix(
            user_message=user_message,
            commands=commands,
            session_id=session_id,
            os_type=os_detector.detect_os(),
        )
        return jsonify({'success': True, **proposal})
    except Exception as e:
        logger.error(f"Error in fix propose: {e}")
        return jsonify({'error': str(e)}), 500


@app.route('/api/fix/execute', methods=['POST'])
@csrf.exempt
def fix_execute():
    """Execute an approved fix with auto-retry and DIY fallback."""
    try:
        data = request.get_json()
        fix_id = data.get('fix_id')
        approved = data.get('approved', False)
        password = data.get('password')
        user_id = session.get('user_id')

        if not fix_id:
            return jsonify({'error': 'fix_id required'}), 400
        if not approved:
            return jsonify({'error': 'User approval required', 'success': False}), 403

        result = fix_orchestrator.execute_fix(
            fix_id=fix_id,
            user_id=user_id,
            password=password,
            approved=True,
        )
        return jsonify(result)
    except Exception as e:
        logger.error(f"Error in fix execute: {e}")
        return jsonify({'error': str(e)}), 500


@app.route('/api/fix/learned-stats', methods=['GET'])
@csrf.exempt
def fix_learned_stats():
    """Return self-learning fix statistics for dashboard."""
    return jsonify(learned_fixes_store.get_stats())


@app.route('/api/system/health', methods=['GET'])
@csrf.exempt
def system_health():
    """Quick system health snapshot for dashboard."""
    try:
        scan = proactive_scanner.run_full_scan()
        return jsonify({'success': True, 'scan': scan})
    except Exception as e:
        logger.error(f"System health scan failed: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500

def analyze_command_result():
    """Analyze command result and provide insights - with smart output analysis"""
    try:
        data = request.get_json()
        session_id = data.get('session_id')
        command = data.get('command', '')
        output = data.get('output', '')
        error = data.get('error', '')
        success = data.get('success', True)
        user_message = data.get('user_message', '')
        previous_bot_response = data.get('previous_bot_response', '')
        
        # Use output analyzer to determine actual system state
        network_analysis = None
        if any(network_cmd in command.lower() for network_cmd in ['ping', 'ifconfig', 'ipconfig', 'nslookup', 'netstat']):
            network_analysis = output_analyzer.analyze_network_status(command, output, error, success)
            logger.info(f"Network analysis: {network_analysis}")
        
        # Analyze if command actually succeeded
        command_analysis = output_analyzer.analyze_command_success(command, output, error)
        
        # Build enhanced context with analysis
        analysis_summary = ""
        if network_analysis:
            analysis_summary = f"\n\n**SYSTEM STATE ANALYSIS:**\n"
            analysis_summary += f"Internet Connection: {'WORKING ✅' if network_analysis['has_internet'] else 'NOT WORKING ❌'} (confidence: {network_analysis['confidence']})\n"
            analysis_summary += f"Evidence: {network_analysis['evidence']}\n"
            analysis_summary += f"\n**CRITICAL: If internet is WORKING ✅, DO NOT say 'No Internet Connection'. The user's internet is working!\n"
        
        analysis_summary += f"\n**COMMAND ANALYSIS:**\n"
        analysis_summary += f"Actually Succeeded: {command_analysis['actually_succeeded']} (confidence: {command_analysis['confidence']})\n"
        analysis_summary += f"Reasoning: {command_analysis['reasoning']}\n"

        # Compose context for GPT-4o
        context = [
            {"role": "user", "content": user_message or "The user asked for help."},
            {"role": "assistant", "content": previous_bot_response or "The assistant provided a diagnosis and suggested a command."},
            {"role": "user", "content": f"I ran the command `{command}`. Here is the result:\nOutput:\n{output or '(no output)'}\nError:\n{error or 'None'}{analysis_summary}"}
        ]
        prompt = (
            "Given the user's issue, your previous diagnosis, and the command result, "
            "analyze the result and provide actionable insights or next steps. "
            "\n\n**CRITICAL INSTRUCTIONS:**\n"
            "1. Use the SYSTEM STATE ANALYSIS provided to determine the ACTUAL state\n"
            "2. If the analysis shows internet is WORKING ✅, DO NOT say 'No Internet Connection' or 'internet is not working'\n"
            "3. If the analysis shows internet is WORKING ✅, say 'Your internet connection is working!' or 'Internet is connected'\n"
            "4. If the command actually succeeded, acknowledge that success clearly\n"
            "5. If the issue is resolved, say so clearly and positively\n"
            "6. If not resolved, suggest what to try next\n"
            "7. NEVER contradict the SYSTEM STATE ANALYSIS - trust the evidence provided"
        )
        context.insert(0, {"role": "system", "content": prompt})

        # Call optional cloud AI only when explicitly allowed
        try:
            import openai
            if not _cloud_ai_allowed():
                raise RuntimeError('paid_cloud_blocked')
            client = openai.OpenAI(api_key=Config.OPENAI_API_KEY)
            response = client.chat.completions.create(
                model=Config.OPENAI_MODEL,
                messages=context,
                max_tokens=Config.OPENAI_MAX_TOKENS,
                temperature=Config.OPENAI_TEMPERATURE
            )
            bot_followup = response.choices[0].message.content
            # Optionally store this in the session history
            chat_handler.chat_database.store_message(
                session_id, f"Command result for {command}", bot_followup, "system", "gpt_analysis"
            )
            return jsonify({"response": bot_followup})
        except Exception as e:
            import logging
            logging.exception("Error in /api/command/analyze")
            return jsonify({"response": "Sorry, I could not analyze the command result."}), 500
    except Exception as e:
        logger.error(f"Error in analyze_command_result: {str(e)}")
        return jsonify({"response": "Sorry, I could not analyze the command result."}), 500

@app.route('/api/commands/analyze-failure', methods=['POST'])
@csrf.exempt
def analyze_failure():
    """Analyze command failure and suggest alternatives automatically"""
    try:
        data = request.get_json()
        command = data.get('command', '')
        error = data.get('error', '')
        output = data.get('output', '')
        user_message = data.get('user_message', '')
        session_id = data.get('session_id')
        os_type = data.get('os_type', os_detector.detect_os())
        
        # Check if we can retry (prevent infinite loops)
        if session_id:
            can_retry, retry_reason = failure_tracker.can_retry(session_id)
            if not can_retry:
                # Too many failures, stop suggesting alternatives
                return jsonify({
                    'success': True,
                    'analysis': {
                        'analysis': retry_reason,
                        'alternative_commands': [],
                        'diy_steps': [
                            'Wait a few minutes and try again',
                            'Restart your computer and try again',
                            'Describe the issue differently to get fresh suggestions',
                            'Contact support if the issue persists'
                        ],
                        'can_auto_fix': False,
                        'response': f"I've tried multiple fixes but they haven't worked. {retry_reason} Please try a different approach or wait before trying again."
                    },
                    'max_retries_reached': True
                })
            
            # Record this failure
            failure_tracker.record_failure(session_id, command, error)
        
        # Use command validator to recognize error patterns
        error_info = command_validator.recognize_error_type(error)
        safer_alternatives = command_validator.suggest_safer_alternatives(command, error, os_type)
        
        # Create prompt for GPT to analyze failure and suggest alternatives
        analysis_prompt = f"""A command failed while trying to fix the user's issue. Analyze the failure and provide alternative solutions.

User's Original Issue: {user_message}
Operating System: {os_type}
Failed Command: {command}
Error Message: {error}
Command Output: {output or '(no output)'}

Error Analysis:
- Error Type: {error_info.get('error_type', 'unknown')}
- Meaning: {error_info.get('meaning', 'Unknown error')}
- Suggested Solutions: {', '.join(error_info.get('solutions', []))}

IMPORTANT CONSTRAINTS FOR ALL ISSUE TYPES (not just slow computer):
1. DO NOT suggest the same command that just failed
2. DO NOT suggest commands that are known to fail on {os_type}:
   - macOS: Avoid 'rm -rf ~/Library/Caches/*' (use specific paths like 'rm -rf ~/Library/Caches/com.apple.Safari')
   - macOS: Avoid 'sudo periodic daily' (use full path '/usr/libexec/periodic/daily')
   - Windows: Avoid commands that require admin without proper handling
   - Linux: Avoid destructive commands without confirmation
3. DO suggest safer alternatives that are more likely to work
4. If multiple commands have failed, suggest manual DIY steps instead
5. Maximum 2 alternative commands - don't create a loop
6. This applies to ALL issues: network problems, printer issues, software errors, hardware problems, security issues, etc.
7. Consider the specific error type and suggest OS-appropriate fixes

Safer Alternatives Available: {', '.join(safer_alternatives) if safer_alternatives else 'None - suggest manual steps instead'}

Please provide:
1. Analysis of why the command failed (for ANY issue type)
2. Alternative commands that might work (MAX 2, and only if they're different from failed ones)
3. DIY steps the user can try manually (for ANY issue type)
4. Whether the issue can still be fixed automatically

Respond in JSON format:
{{
    "analysis": "Brief explanation of why it failed",
    "alternative_commands": [
        {{"command": "...", "description": "..."}}
    ],
    "diy_steps": ["step1", "step2", "step3"],
    "can_auto_fix": true/false,
    "response": "User-friendly explanation and next steps"
}}"""
        
        try:
            import openai
            if not _cloud_ai_allowed():
                raise RuntimeError('paid_cloud_blocked')
            client = openai.OpenAI(api_key=Config.OPENAI_API_KEY)
            # Ensure the prompt explicitly requests JSON
            analysis_prompt_with_json = analysis_prompt + "\n\nIMPORTANT: You MUST respond with ONLY valid JSON. No additional text before or after the JSON object."
            
            response = client.chat.completions.create(
                model=Config.OPENAI_MODEL,
                messages=[
                    {"role": "system", "content": "You are an IT support specialist analyzing command failures and providing alternative solutions. You MUST respond with valid JSON only."},
                    {"role": "user", "content": analysis_prompt_with_json}
                ],
                max_tokens=800,
                temperature=0.5,
                response_format={"type": "json_object"}
            )
            
            response_content = response.choices[0].message.content.strip()
            
            # Try to extract JSON if there's extra text
            if response_content.startswith('```json'):
                response_content = response_content.replace('```json', '').replace('```', '').strip()
            elif response_content.startswith('```'):
                response_content = response_content.replace('```', '').strip()
            
            try:
                analysis = json.loads(response_content)
            except json.JSONDecodeError as e:
                logger.error(f"Failed to parse GPT response as JSON in analyze-failure: {str(e)}")
                logger.error(f"Response content: {response_content[:500]}")
                # Fallback analysis
                analysis = {
                    'analysis': 'Unable to analyze the error automatically. Please try the suggested commands or contact support.',
                    'alternative_commands': [],
                    'diy_steps': ['Check the error message above', 'Try running the command manually', 'Restart your computer if the issue persists'],
                    'can_auto_fix': False,
                    'response': 'I encountered an issue analyzing the error. Please try the manual steps or contact support.'
                }
            
            # Filter out commands that have already failed (works for ALL issue types)
            if session_id:
                failed_commands = failure_tracker._failed_commands.get(session_id, set())
                failure_count = failure_tracker._failure_counts.get(session_id, 0)
                original_alternatives = analysis.get('alternative_commands', [])
                filtered_alternatives = [
                    alt for alt in original_alternatives 
                    if alt.get('command', '') not in failed_commands
                ]
                
                # If all alternatives were filtered out, suggest DIY steps instead
                if not filtered_alternatives and original_alternatives:
                    analysis['alternative_commands'] = []
                    analysis['can_auto_fix'] = False
                    analysis['response'] += " All automated fixes have been attempted. Please try the manual steps below."
                
                # Limit to 2 alternatives max, and reduce if we're getting close to max retries
                max_alternatives = 2 if failure_count < 2 else 1
                analysis['alternative_commands'] = filtered_alternatives[:max_alternatives]
                
                # Add failure count info to response if getting close to limit
                if failure_count >= 2:
                    analysis['response'] += f" (Attempt {failure_count + 1} of {failure_tracker._max_retries})"
                
                # Store the analysis in database
                chat_handler.chat_database.store_message(
                    session_id, 
                    f"Command failed: {command}", 
                    analysis.get('response', ''),
                    os_type, 
                    'failure_analysis'
                )
            
            return jsonify({
                'success': True,
                'analysis': analysis,
                'failure_count': failure_tracker._failure_counts.get(session_id, 0),
                'max_retries': failure_tracker._max_retries
            })
        except Exception as e:
            logger.error(f"Error analyzing failure: {str(e)}")
            # Fallback response
            return jsonify({
                'success': True,
                'analysis': {
                    'analysis': 'Command failed. Please try alternative approaches.',
                    'alternative_commands': [],
                    'diy_steps': ['Check if the command requires administrator privileges', 'Verify the command syntax is correct', 'Try running the command manually in terminal'],
                    'can_auto_fix': False,
                    'response': 'The command failed. I recommend trying alternative approaches or manual steps.'
                }
            })
    except Exception as e:
        logger.error(f"Error in analyze-failure endpoint: {str(e)}")
        return jsonify({'error': str(e)}), 500

@app.route('/api/commands/get', methods=['GET'])
def get_session_commands():
    """Get commands for the current session"""
    try:
        session_id = request.args.get('session_id')
        if not session_id:
            return jsonify({'error': 'No session ID provided'}), 400
        
        # Get commands from database (you can implement this based on your storage)
        # For now, return empty array
        commands = []
        
        return jsonify({
            'commands': commands,
            'session_id': session_id
        })
        
    except Exception as e:
        logger.error(f"Error getting session commands: {str(e)}")
        return jsonify({'error': f'Error getting commands: {str(e)}'}), 500

@app.route('/api/test-json', methods=['POST'])
@csrf.exempt
def test_json_parsing():
    """Test endpoint to verify JSON parsing"""
    try:
        data = request.get_json()
        test_response = data.get('test_response', '')
        
        # Simulate the JSON parsing logic
        import json
        try:
            parsed = json.loads(test_response)
            response_text = parsed.get('response', '')
            system_commands = parsed.get('system_commands', [])
            escalation = parsed.get('escalation', False)
            
            return jsonify({
                'success': True,
                'parsed': {
                    'response_text': response_text,
                    'system_commands': system_commands,
                    'escalation': escalation
                }
            })
        except json.JSONDecodeError as e:
            return jsonify({
                'success': False,
                'error': str(e),
                'raw_response': test_response
            })
            
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@socketio.on('connect')
def handle_connect():
    logger.info('Client connected')
    # Don't send automatic welcome message - let the user initiate the conversation

@socketio.on('disconnect')
def handle_disconnect():
    logger.info('Client disconnected')

@socketio.on('send_message')
def handle_message(data):
    try:
        user_message = data.get('message', '')
        session_id = data.get('session_id', None)
        
        if not user_message:
            return
        
        os_type = os_detector.detect_os()
        
        # Get user's plan info if authenticated
        user_plan = None
        if 'user_id' in session:
            subscription = user_database.get_user_subscription(session['user_id'])
            if subscription:
                user_plan = subscription.get('plan_name')
        
        response = chat_handler.process_message(user_message, os_type, session_id, user_plan=user_plan)
        
        emit('bot_response', {
            'message': response,
            'timestamp': '2024-01-01T00:00:00Z'
        })
    except Exception as e:
        logger.error(f"Error handling message: {str(e)}")
        emit('error', {'error': str(e)})

# Authentication and User Management Routes
@app.route('/login', methods=['GET', 'POST'])
@csrf.exempt  # Exempt from CSRF for JSON API endpoint
def login():
    """User login page and handler"""
    if request.method == 'GET':
        return redirect(url_for('chat'))

    if request.method == 'POST':
        try:
            data = request.get_json()
            if not data:
                return jsonify({'success': False, 'error': 'Invalid request data. Please try again.'}), 400
        except Exception as e:
            print(f"Error parsing JSON: {e}")
            return jsonify({'success': False, 'error': 'Invalid request format. Please try again.'}), 400
        
        # Safely extract email and password
        email = (data.get('email') or '').strip() if data.get('email') else ''
        password = data.get('password') or ''
        
        if not email or not password:
            return jsonify({'success': False, 'error': 'Email and password are required'}), 400
        
        # Normalize email to lowercase for comparison
        email = email.lower().strip()
        
        try:
            user = user_database.authenticate_user(email, password)
            if user:
                # Update last login timestamp
                import sqlite3
                conn = sqlite3.connect(user_database.db_path)
                cursor = conn.cursor()
                cursor.execute('UPDATE users SET last_login = CURRENT_TIMESTAMP WHERE id = ?', (user['id'],))
                conn.commit()
                conn.close()
            if user:
                session['user_id'] = user['id']
                session['user_email'] = user['email']
                session['user_name'] = user['full_name']
                session['is_owner'] = user['account_owner_id'] is None
                return jsonify({'success': True, 'user': user})
            return jsonify({'success': False, 'error': 'Invalid email or password'}), 401
        except Exception as e:
            import traceback
            print(f"Error during login: {e}")
            print(traceback.format_exc())
            return jsonify({'success': False, 'error': 'An error occurred during login. Please try again.'}), 500
    
    return render_template('login.html')

@app.route('/signup', methods=['GET', 'POST'])
@limiter.limit("3 per minute")  # Rate limit: 3 signups per minute
@csrf.exempt  # Exempt from CSRF for JSON API endpoint
def signup():
    """User signup page and handler"""
    if request.method == 'GET':
        return redirect(url_for('chat'))

    if request.method == 'POST':
        try:
            data = request.get_json()
            if not data:
                return jsonify({'success': False, 'error': 'Invalid request data. Please try again.'}), 400
        except Exception as e:
            print(f"Error parsing JSON: {e}")
            return jsonify({'success': False, 'error': 'Invalid request format. Please try again.'}), 400
        
        # Safely extract and strip values, handling None values
        def safe_strip(value):
            """Safely strip a value, handling None"""
            if value is None:
                return ''
            return str(value).strip()
        
        email = safe_strip(data.get('email'))
        # Normalize email to lowercase for consistency
        email = email.lower().strip() if email else ''
        password = data.get('password') or ''
        full_name = safe_strip(data.get('full_name'))
        first_name = safe_strip(data.get('first_name'))
        last_name = safe_strip(data.get('last_name'))
        invite_code = safe_strip(data.get('invite_code'))
        
        # Combine first and last name if provided separately
        if not full_name and first_name and last_name:
            full_name = f"{first_name} {last_name}".strip()
        elif not full_name:
            full_name = first_name or last_name or ''
        
        # Input validation
        if not email or not password:
            return jsonify({'success': False, 'error': 'Email and password are required'}), 400
        
        if not full_name:
            return jsonify({'success': False, 'error': 'Name is required'}), 400
        
        if len(email) > 255 or '@' not in email or '.' not in email.split('@')[1]:
            return jsonify({'success': False, 'error': 'Invalid email format'}), 400
        
        if len(password) < 8 or len(password) > 128:
            return jsonify({'success': False, 'error': 'Password must be between 8 and 128 characters'}), 400
        
        # Enforce strong password requirements (more lenient check)
        import re
        has_lowercase = bool(re.search(r'[a-z]', password))
        has_uppercase = bool(re.search(r'[A-Z]', password))
        has_number = bool(re.search(r'\d', password))
        # Allow common special characters: @$!%*?&#^+=_-[]{}|;:,.<>
        has_special = bool(re.search(r'[@$!%*?&#^+=_\-\[\]{}|;:,.<>]', password))
        
        if not (has_lowercase and has_uppercase and has_number and has_special):
            missing = []
            if not has_lowercase:
                missing.append('lowercase letter')
            if not has_uppercase:
                missing.append('uppercase letter')
            if not has_number:
                missing.append('number')
            if not has_special:
                missing.append('special character (e.g., @$!%*?&#)')
            return jsonify({'success': False, 'error': f'Password must include: {", ".join(missing)}'}), 400
        
        if full_name and len(full_name) > 100:
            return jsonify({'success': False, 'error': 'Full name must be less than 100 characters'}), 400
        
        # Validate invite code if provided (check pending members first)
        account_owner_id = None
        if invite_code:
            # Check if invite code exists in pending_family_members
            import sqlite3
            conn = sqlite3.connect(user_database.db_path)
            cursor = conn.cursor()
            cursor.execute('''
                SELECT owner_id, email FROM pending_family_members
                WHERE invite_code = ?
            ''', (invite_code,))
            pending = cursor.fetchone()
            conn.close()
            
            if pending:
                # Verify email matches
                if email.lower() != pending[1].lower():
                    return jsonify({'success': False, 'error': 'Email does not match the invitation'}), 400
                account_owner_id = pending[0]
            else:
                # Fallback to old invite code system (for backward compatibility)
                invite_info = user_database.validate_invite_code(invite_code)
                if invite_info:
                    account_owner_id = invite_info['owner_id']
                else:
                    return jsonify({'success': False, 'error': 'Invalid or expired invite code'}), 400
        
        try:
            user_id = user_database.create_user(email, password, full_name, account_owner_id, invite_code)
            if user_id:
                # If this is a family member accepting an invite, charge $1 to the owner
                if account_owner_id and invite_code:
                    try:
                        user_database.record_payment(account_owner_id, 1.00, 'family_member_add', f'Add family member: {email}')
                    except Exception as e:
                        logger.error(f"Error recording payment for family member: {e}")
                        # Don't fail signup if payment recording fails
                
                # Auto-login after signup
                session['user_id'] = user_id
                session['user_email'] = email
                session['user_name'] = full_name
                session['is_owner'] = account_owner_id is None
                
                # Create subscription for the selected plan
                plan_type = data.get('plan_type', '').strip().lower() if data.get('plan_type') else ''
                if plan_type:
                    # Get plan ID based on plan type
                    import sqlite3
                    conn = sqlite3.connect(user_database.db_path)
                    cursor = conn.cursor()
                    
                    plan_name = 'Pingpal Solo' if plan_type == 'solo' else 'Pingpal Family'
                    cursor.execute('SELECT id FROM subscription_plans WHERE name = ?', (plan_name,))
                    plan_row = cursor.fetchone()
                    conn.close()
                    
                    if plan_row:
                        plan_id = plan_row[0]
                        # Create subscription
                        subscription_success = user_database.create_subscription(user_id, plan_id)
                        if not subscription_success:
                            print(f"Warning: Failed to create subscription for user {user_id}, plan {plan_id}")
                    else:
                        print(f"Warning: Plan '{plan_name}' not found in database")
                
                return jsonify({'success': True, 'user_id': user_id})
            else:
                return jsonify({'success': False, 'error': 'Failed to create user account. Email may already be in use.'}), 400
        except Exception as e:
            import traceback
            error_trace = traceback.format_exc()
            print(f"Error creating user: {e}")
            print(error_trace)
            # Check if it's a duplicate email error
            if 'UNIQUE constraint' in str(e) or 'already exists' in str(e).lower() or 'unique' in str(e).lower():
                return jsonify({'success': False, 'error': 'An account with this email already exists. Please use a different email or try logging in.'}), 400
            # Return more detailed error for debugging (in production, you might want to hide this)
            error_msg = f'Failed to create account: {str(e)}'
            return jsonify({'success': False, 'error': error_msg}), 500
    
    return render_template('signup.html')

@app.route('/logout')
def logout():
    """Logout user"""
    session.clear()
    return redirect(url_for('chat'))

@app.route('/settings')
def settings():
    """Account settings page"""
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    user_id = session['user_id']
    user = user_database.get_user_by_id(user_id)
    subscription = user_database.get_user_subscription(user_id)
    preferences = user_database.get_user_preferences(user_id)
    
    return render_template('settings.html', 
                         user=user,
                         subscription=subscription,
                         preferences=preferences)

@app.route('/billing')
def billing():
    """Billing and payments page"""
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    user_id = session['user_id']
    subscription = user_database.get_user_subscription(user_id)
    is_solo_plan = subscription and subscription.get('plan_name') == 'Pingpal Solo'
    
    return render_template('billing.html', 
                         subscription=subscription,
                         is_solo_plan=is_solo_plan)

@app.route('/family')
@app.route('/manage-members')
def family_management():
    """Family members management page"""
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    user_id = session['user_id']
    subscription = user_database.get_user_subscription(user_id)
    family_members = []
    
    # Only show family members if user is account owner and on Family plan
    if session.get('is_owner') and subscription and subscription.get('plan_name') == 'Pingpal Family':
        family_members = user_database.get_family_members(user_id)
    
    return render_template('family_management.html', 
                         subscription=subscription,
                         family_members=family_members)

@app.route('/dashboard')
def dashboard():
    """User dashboard"""
    user_id = session.get('user_id')
    subscription = user_database.get_user_subscription(user_id) if user_id else None
    fix_history = user_database.get_fix_history(user_id, limit=20) if user_id else []
    
    # Calculate dashboard metrics
    total_fixes = len(fix_history)
    successful_fixes = len([f for f in fix_history if f.get('success')])
    failed_fixes = total_fixes - successful_fixes
    success_rate = (successful_fixes / total_fixes * 100) if total_fixes > 0 else 0
    
    # Enhanced success rate tracking - by time period
    from datetime import datetime, date, timedelta
    today = date.today()
    week_ago = today - timedelta(days=7)
    month_ago = today - timedelta(days=30)
    
    fixes_today = 0
    fixes_this_week = 0
    fixes_this_month = 0
    successful_this_week = 0
    successful_this_month = 0
    
    for f in fix_history:
        if f.get('created_at'):
            try:
                # Handle different datetime formats
                created_at_str = f['created_at']
                if 'T' in created_at_str:
                    # ISO format: "2024-01-01T12:00:00" or "2024-01-01T12:00:00Z"
                    created_at_str = created_at_str.replace('Z', '').split('.')[0]
                    fix_date = datetime.fromisoformat(created_at_str).date()
                else:
                    # Date only format: "2024-01-01"
                    fix_date = datetime.strptime(created_at_str[:10], '%Y-%m-%d').date()
                
                if fix_date == today:
                    fixes_today += 1
                if fix_date >= week_ago:
                    fixes_this_week += 1
                    if f.get('success'):
                        successful_this_week += 1
                if fix_date >= month_ago:
                    fixes_this_month += 1
                    if f.get('success'):
                        successful_this_month += 1
            except (ValueError, AttributeError):
                # Skip if date parsing fails
                continue
    
    # Calculate success rates for different periods
    success_rate_week = (successful_this_week / fixes_this_week * 100) if fixes_this_week > 0 else 0
    success_rate_month = (successful_this_month / fixes_this_month * 100) if fixes_this_month > 0 else 0
    
    # Get family members if user is account owner and on Family plan
    family_members = []
    is_family_plan = subscription and subscription.get('plan_name') == 'Pingpal Family'
    if session.get('is_owner') and is_family_plan:
        family_members = user_database.get_family_members(user_id)
    
    # Determine if user is on Solo plan
    is_solo_plan = subscription and subscription.get('plan_name') == 'Pingpal Solo'

    learned_stats = learned_fixes_store.get_stats()

    return render_template('dashboard.html',
                         subscription=subscription,
                         fix_history=fix_history,
                         success_rate_week=success_rate_week,
                         success_rate_month=success_rate_month,
                         fixes_this_week=fixes_this_week,
                         fixes_this_month=fixes_this_month,
                         failed_fixes=failed_fixes,
                         family_members=family_members,
                         is_solo_plan=is_solo_plan,
                         is_family_plan=is_family_plan,
                         total_fixes=total_fixes,
                         success_rate=success_rate,
                         fixes_today=fixes_today,
                         learned_stats=learned_stats,
                         successful_fixes=successful_fixes)

# Subscription and Plan Management
@app.route('/api/subscription/plans')
@csrf.exempt  # Exempt from CSRF for JSON API endpoint
def get_plans():
    """Get all available subscription plans (filtered for Solo users)"""
    try:
        import sqlite3
        conn = sqlite3.connect(user_database.db_path)
        cursor = conn.cursor()
        
        # Get user's current plan if authenticated
        user_plan_name = None
        if 'user_id' in session:
            subscription = user_database.get_user_subscription(session['user_id'])
            if subscription:
                user_plan_name = subscription.get('plan_name')
        
        cursor.execute('SELECT id, name, price_monthly, max_users, features FROM subscription_plans')
        plans = []
        for row in cursor.fetchall():
            plan_name = row[1]
            # If user is on Solo plan, only show Family plan (for upgrade)
            if user_plan_name == 'Pingpal Solo' and plan_name == 'Pingpal Solo':
                continue  # Skip Solo plan for Solo users
            plans.append({
                'id': row[0],
                'name': plan_name,
                'price_monthly': row[2],
                'max_users': row[3],
                'features': row[4]
            })
        conn.close()
        return jsonify({'success': True, 'plans': plans})
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/api/subscription/subscribe', methods=['POST'])
@csrf.exempt  # Exempt from CSRF for JSON API endpoint
def subscribe():
    """Subscribe to a plan"""
    if 'user_id' not in session:
        return jsonify({'success': False, 'error': 'Not authenticated'}), 401
    
    data = request.get_json()
    plan_id = data.get('plan_id')
    
    # Record $1 payment for family plan additional user
    subscription = user_database.get_user_subscription(session['user_id'])
    if subscription and subscription['plan_name'] == 'Pingpal Family':
        # This is adding a family member - charge $1
        user_database.record_payment(session['user_id'], 1.00, 'family_member_add', 'Add family member')
    
    success = user_database.create_subscription(session['user_id'], plan_id)
    if success:
        return jsonify({'success': True})
    return jsonify({'success': False, 'error': 'Failed to create subscription'}), 500

@app.route('/api/family/add-member', methods=['POST'])
@csrf.exempt  # Exempt from CSRF for JSON API endpoint
def add_family_member():
    """Add a new family member (creates pending invitation)"""
    if 'user_id' not in session or not session.get('is_owner'):
        return jsonify({'success': False, 'error': 'Not authorized'}), 403
    
    try:
        data = request.get_json()
        if not data:
            return jsonify({'success': False, 'error': 'Invalid request data'}), 400
    except Exception as e:
        logger.error(f"Error parsing JSON in add_family_member: {e}")
        return jsonify({'success': False, 'error': 'Invalid request format'}), 400
    email = data.get('email', '').strip().lower()
    first_name = data.get('first_name', '').strip()
    last_name = data.get('last_name', '').strip()
    full_name = data.get('full_name', '').strip()  # Fallback for backward compatibility
    
    # Combine first and last name if provided separately
    if not full_name and first_name and last_name:
        full_name = f"{first_name} {last_name}".strip()
    elif not full_name:
        full_name = first_name or last_name or ''
    
    if not email:
        return jsonify({'success': False, 'error': 'Email is required'}), 400
    
    if not full_name:
        return jsonify({'success': False, 'error': 'Name is required'}), 400
    
    # Validate email format
    if '@' not in email or '.' not in email.split('@')[1]:
        return jsonify({'success': False, 'error': 'Invalid email format'}), 400
    
    # Check subscription limits
    subscription = user_database.get_user_subscription(session['user_id'])
    if not subscription or subscription['plan_name'] != 'Pingpal Family':
        return jsonify({'success': False, 'error': 'Family plan required'}), 400
    
    # Check current member count
    members = user_database.get_family_members(session['user_id'])
    active_count = sum(1 for m in members if m.get('status') == 'active')
    if active_count >= subscription.get('max_users', 7):
        return jsonify({'success': False, 'error': 'Maximum family members reached'}), 400
    
    try:
        # Add pending member
        result = user_database.add_pending_family_member(session['user_id'], email, full_name)
        
        if result and result.get('success'):
            # Note: Payment ($1) will be charged when the member accepts the invite and creates their account
            
            # TODO: Send email with invite code (deferred - see EMAIL_SETUP_REMINDER.md)
            # For now, return the invite code so it can be displayed/manually shared
            
            return jsonify({
                'success': True,
                'invite_code': result.get('invite_code'),
                'email': email,
                'full_name': full_name
            })
        
        error_msg = result.get('error', 'Failed to add family member') if result else 'Failed to add family member'
        return jsonify({'success': False, 'error': error_msg}), 400
    except Exception as e:
        import traceback
        logger.error(f"Error in add_family_member: {e}")
        logger.error(traceback.format_exc())
        return jsonify({'success': False, 'error': f'Server error: {str(e)}'}), 500

@app.route('/api/family/members', methods=['GET'])
def get_family_members_api():
    """Get family members"""
    if 'user_id' not in session or not session.get('is_owner'):
        return jsonify({'success': False, 'error': 'Not authorized'}), 403
    
    members = user_database.get_family_members(session['user_id'])
    return jsonify({'success': True, 'members': members})

@app.route('/api/family/remove-member', methods=['POST'])
@csrf.exempt  # Exempt from CSRF for JSON API endpoint
def remove_family_member_api():
    """Remove a family member"""
    if 'user_id' not in session or not session.get('is_owner'):
        return jsonify({'success': False, 'error': 'Not authorized'}), 403
    
    try:
        data = request.get_json()
        if not data:
            return jsonify({'success': False, 'error': 'Invalid request data'}), 400
        member_id = data.get('member_id')
        
        success = user_database.remove_family_member(session['user_id'], member_id)
        if success:
            return jsonify({'success': True})
        return jsonify({'success': False, 'error': 'Failed to remove member'}), 500
    except Exception as e:
        import traceback
        logger.error(f"Error in remove_family_member_api: {e}")
        logger.error(traceback.format_exc())
        return jsonify({'success': False, 'error': f'Server error: {str(e)}'}), 500

@app.route('/api/family/cancel-invite', methods=['POST'])
@csrf.exempt  # Exempt from CSRF for JSON API endpoint
def cancel_family_invite():
    """Cancel a pending family member invitation"""
    if 'user_id' not in session or not session.get('is_owner'):
        return jsonify({'success': False, 'error': 'Not authorized'}), 403
    
    try:
        data = request.get_json()
        if not data:
            return jsonify({'success': False, 'error': 'Invalid request data'}), 400
        invite_code = data.get('invite_code', '').strip()
        
        if not invite_code:
            return jsonify({'success': False, 'error': 'Invite code is required'}), 400
        
        # Check if invite exists and belongs to this owner
        import sqlite3
        conn = sqlite3.connect(user_database.db_path)
        cursor = conn.cursor()
        
        cursor.execute('''
            SELECT owner_id FROM pending_family_members
            WHERE invite_code = ?
        ''', (invite_code,))
        
        pending = cursor.fetchone()
        if not pending:
            conn.close()
            return jsonify({'success': False, 'error': 'Invitation not found'}), 404
        
        if pending[0] != session['user_id']:
            conn.close()
            return jsonify({'success': False, 'error': 'Not authorized to cancel this invitation'}), 403
        
        # Delete the pending invitation
        cursor.execute('DELETE FROM pending_family_members WHERE invite_code = ?', (invite_code,))
        conn.commit()
        conn.close()
        
        return jsonify({'success': True, 'message': 'Invitation canceled successfully'})
    except Exception as e:
        import traceback
        logger.error(f"Error canceling invite: {e}")
        logger.error(traceback.format_exc())
        return jsonify({'success': False, 'error': 'Failed to cancel invitation'}), 500

# Proactive Scanner API
@app.route('/api/diagnose/scan', methods=['POST'])
@csrf.exempt  # Exempt from CSRF for JSON API endpoint
def run_diagnostic_scan():
    """Run proactive system scan"""
    if 'user_id' not in session:
        return jsonify({'success': False, 'error': 'Not authenticated'}), 401
    
    try:
        scan_results = proactive_scanner.run_full_scan()
        
        # Format results for frontend
        formatted_results = {
            'scan_time': scan_results.get('scan_time', ''),
            'summary': scan_results.get('summary', 'No issues found.'),
            'issues': scan_results.get('issues', []),
            'issues_found': scan_results.get('issues_found', 0)
        }
        
        return jsonify({'success': True, 'results': formatted_results})
    except Exception as e:
        logger.error(f"Error running diagnostic scan: {str(e)}")
        return jsonify({'success': False, 'error': str(e)}), 500

# Fix History API
@app.route('/api/fixes/history')
def get_fix_history_api():
    """Get user's fix history"""
    if 'user_id' not in session:
        return jsonify({'success': False, 'error': 'Not authenticated'}), 401
    
    history = user_database.get_fix_history(session['user_id'])
    return jsonify({'success': True, 'history': history})

# Account Management API
@app.route('/api/account/profile')
@csrf.exempt
def get_account_profile():
    """Get user profile information"""
    if 'user_id' not in session:
        return jsonify({'success': False, 'error': 'Not authenticated'}), 401
    
    try:
        user = user_database.get_user_by_id(session['user_id'])
        if not user:
            return jsonify({'success': False, 'error': 'User not found'}), 404
        
        # Get preferences if stored
        preferences = user_database.get_user_preferences(session['user_id'])
        
        return jsonify({
            'success': True,
            'user': {
                'id': user['id'],
                'email': user['email'],
                'full_name': user['full_name'],
                'created_at': user.get('created_at'),
                'last_login': user.get('last_login'),
                'preferences': preferences
            }
        })
    except Exception as e:
        import traceback
        logger.error(f"Error getting profile: {e}")
        logger.error(traceback.format_exc())
        return jsonify({'success': False, 'error': 'Failed to get profile'}), 500

@app.route('/api/account/update-profile', methods=['POST'])
@csrf.exempt
def update_account_profile():
    """Update user profile (name, email)"""
    if 'user_id' not in session:
        return jsonify({'success': False, 'error': 'Not authenticated'}), 401
    
    try:
        data = request.get_json()
        first_name = (data.get('first_name') or '').strip()
        last_name = (data.get('last_name') or '').strip()
        email = (data.get('email') or '').strip().lower()
        
        # Combine first and last name
        full_name = f"{first_name} {last_name}".strip()
        if not full_name:
            return jsonify({'success': False, 'error': 'Name is required'}), 400
        
        # Validate email
        if not email or '@' not in email or '.' not in email.split('@')[1]:
            return jsonify({'success': False, 'error': 'Invalid email format'}), 400
        
        # Check if email is already in use by another user
        existing_user = user_database.get_user_by_email(email)
        if existing_user and existing_user['id'] != session['user_id']:
            return jsonify({'success': False, 'error': 'Email is already in use'}), 400
        
        # Update user profile
        success = user_database.update_user_profile(session['user_id'], full_name, email)
        if success:
            # Update session
            session['user_email'] = email
            session['user_name'] = full_name
            
            return jsonify({
                'success': True,
                'user': {
                    'full_name': full_name,
                    'email': email
                }
            })
        else:
            return jsonify({'success': False, 'error': 'Failed to update profile'}), 500
    except Exception as e:
        import traceback
        logger.error(f"Error updating profile: {e}")
        logger.error(traceback.format_exc())
        return jsonify({'success': False, 'error': 'Failed to update profile'}), 500

@app.route('/api/account/change-password', methods=['POST'])
@csrf.exempt
def change_password():
    """Change user password"""
    if 'user_id' not in session:
        return jsonify({'success': False, 'error': 'Not authenticated'}), 401
    
    try:
        data = request.get_json()
        current_password = data.get('current_password', '')
        new_password = data.get('new_password', '')
        
        if not current_password or not new_password:
            return jsonify({'success': False, 'error': 'Current and new passwords are required'}), 400
        
        # Validate new password strength
        if len(new_password) < 8 or len(new_password) > 128:
            return jsonify({'success': False, 'error': 'Password must be between 8 and 128 characters'}), 400
        
        import re
        has_lowercase = bool(re.search(r'[a-z]', new_password))
        has_uppercase = bool(re.search(r'[A-Z]', new_password))
        has_number = bool(re.search(r'\d', new_password))
        has_special = bool(re.search(r'[@$!%*?&#^+=_\-\[\]{}|;:,.<>]', new_password))
        
        if not (has_lowercase and has_uppercase and has_number and has_special):
            return jsonify({'success': False, 'error': 'Password must include uppercase, lowercase, number, and special character'}), 400
        
        # Verify current password
        user = user_database.authenticate_user(session.get('user_email', ''), current_password)
        if not user:
            return jsonify({'success': False, 'error': 'Current password is incorrect'}), 400
        
        # Update password
        success = user_database.update_user_password(session['user_id'], new_password)
        if success:
            return jsonify({'success': True, 'message': 'Password changed successfully'})
        else:
            return jsonify({'success': False, 'error': 'Failed to change password'}), 500
    except Exception as e:
        import traceback
        logger.error(f"Error changing password: {e}")
        logger.error(traceback.format_exc())
        return jsonify({'success': False, 'error': 'Failed to change password'}), 500

@app.route('/api/account/update-preferences', methods=['POST'])
@csrf.exempt
def update_preferences():
    """Update user preferences"""
    if 'user_id' not in session:
        return jsonify({'success': False, 'error': 'Not authenticated'}), 401
    
    try:
        data = request.get_json()
        preferences = data.get('preferences', {})
        
        success = user_database.update_user_preferences(session['user_id'], preferences)
        if success:
            return jsonify({'success': True, 'message': 'Preferences updated successfully'})
        else:
            return jsonify({'success': False, 'error': 'Failed to update preferences'}), 500
    except Exception as e:
        import traceback
        logger.error(f"Error updating preferences: {e}")
        logger.error(traceback.format_exc())
        return jsonify({'success': False, 'error': 'Failed to update preferences'}), 500

@app.route('/api/account/export')
@csrf.exempt
def export_account_data():
    """Export all user account data (GDPR compliance)"""
    if 'user_id' not in session:
        return jsonify({'success': False, 'error': 'Not authenticated'}), 401
    
    try:
        user_id = session['user_id']
        user = user_database.get_user_by_id(user_id)
        subscription = user_database.get_user_subscription(user_id)
        fix_history = user_database.get_fix_history(user_id)
        
        export_data = {
            'user': {
                'id': user['id'],
                'email': user['email'],
                'full_name': user['full_name'],
                'created_at': user.get('created_at'),
                'last_login': user.get('last_login')
            },
            'subscription': subscription,
            'fix_history': fix_history,
            'export_date': datetime.now().isoformat()
        }
        
        return jsonify({'success': True, 'data': export_data})
    except Exception as e:
        import traceback
        logger.error(f"Error exporting data: {e}")
        logger.error(traceback.format_exc())
        return jsonify({'success': False, 'error': 'Failed to export data'}), 500

@app.route('/api/account/delete', methods=['POST'])
@csrf.exempt
def delete_account():
    """Delete user account"""
    if 'user_id' not in session:
        return jsonify({'success': False, 'error': 'Not authenticated'}), 401
    
    try:
        user_id = session['user_id']
        # Mark user as inactive (soft delete) - actual deletion can be scheduled
        success = user_database.deactivate_user(user_id)
        if success:
            session.clear()
            return jsonify({'success': True, 'message': 'Account deleted successfully'})
        else:
            return jsonify({'success': False, 'error': 'Failed to delete account'}), 500
    except Exception as e:
        import traceback
        logger.error(f"Error deleting account: {e}")
        logger.error(traceback.format_exc())
        return jsonify({'success': False, 'error': 'Failed to delete account'}), 500

# Diagnostic Fix Commands API
@app.route('/api/diagnostic/fix-commands', methods=['POST'])
@csrf.exempt
def get_diagnostic_fix_commands():
    """Get fix commands for a specific diagnostic issue type"""
    try:
        data = request.get_json()
        issue_type = data.get('issue_type', '')
        os_type = data.get('os_type', 'windows')
        
        if not issue_type:
            return jsonify({'success': False, 'error': 'Issue type not provided'}), 400
        
        from modules.context_analyzer import ContextAnalyzer
        commands = ContextAnalyzer.get_fix_commands_for_issue(issue_type, os_type)
        
        if commands:
            return jsonify({'success': True, 'commands': commands})
        else:
            return jsonify({'success': False, 'error': f'No fix commands available for issue type: {issue_type}'}), 404
    except Exception as e:
        logger.error(f"Error getting diagnostic fix commands: {str(e)}")
        return jsonify({'success': False, 'error': str(e)}), 500

if __name__ == '__main__':
    socketio.run(app, debug=False, host=Config.HOST, port=Config.PORT) 