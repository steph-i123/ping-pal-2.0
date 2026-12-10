#!/usr/bin/env python3
"""
Pingpal Startup Script
A simple script to run the Pingpal application
"""

import os
import sys
import subprocess
from pathlib import Path

def check_python_version():
    """Check if Python version is compatible"""
    if sys.version_info < (3, 8):
        print("❌ Error: Python 3.8 or higher is required")
        print(f"Current version: {sys.version}")
        sys.exit(1)
    print(f"✅ Python version: {sys.version.split()[0]}")

def check_dependencies():
    """Check if required dependencies are installed"""
    required_packages = [
        'flask', 'flask-socketio', 'openai',
        'psutil', 'requests'
    ]
    
    missing_packages = []
    
    for package in required_packages:
        try:
            __import__(package.replace('-', '_'))
        except ImportError:
            missing_packages.append(package)
    
    if missing_packages:
        print("❌ Missing required packages:")
        for package in missing_packages:
            print(f"   - {package}")
        print("\nInstall missing packages with:")
        print("pip install -r requirements.txt")
        sys.exit(1)
    
    print("✅ All required packages are installed")

def check_environment():
    """Check environment configuration (Ollama-first)."""
    env_file = Path('.env')

    if not env_file.exists():
        print("⚠️  Warning: .env file not found")
        print("Creating .env file from template...")

        if Path('env.example').exists():
            import shutil
            shutil.copy('env.example', '.env')
            print("✅ Created .env file from template")
            print("⚠️  Review .env — default AI provider is local Ollama (no paid API required)")
        else:
            print("⚠️  env.example not found; continuing with defaults (AI_PROVIDER=ollama)")
    else:
        print("✅ .env file found")

    from dotenv import load_dotenv
    load_dotenv()

    try:
        from modules.ai.factory import get_startup_provider_report
        report = get_startup_provider_report()
        health = report.get('health') or {}
        print(f"🤖 AI provider: {report.get('configured_provider')} (active={report.get('active_provider')})")
        print(f"🧠 AI model: {report.get('configured_model')}")
        print(f"💸 Allow paid provider: {report.get('allow_paid_provider')}")
        print(f"📡 Ollama/AI status: {health.get('status')} — {health.get('message')}")
        details = health.get('details') or {}
        if details.get('memory_available_gb') is not None:
            print(
                f"💾 Memory: {details.get('memory_available_gb')} GB available / "
                f"{details.get('memory_total_gb')} GB total"
            )
        if details.get('tool_calling'):
            print(f"🛠️  Tool calling: {details.get('tool_calling')}")
        if not health.get('ready'):
            print("ℹ️  Conversational AI is offline until Ollama is ready. Quick Tools still work.")
        else:
            # Keep model loaded so the first user message is not a cold start
            try:
                from modules.ai.factory import create_provider
                provider = create_provider()
                if hasattr(provider, 'warm_model'):
                    print("🔥 Warming local model (keep_alive)…")
                    provider.warm_model()
            except Exception as warm_exc:
                print(f"⚠️  Model warm skipped: {type(warm_exc).__name__}")
    except Exception as exc:
        print(f"⚠️  Could not run AI startup diagnostic: {type(exc).__name__}")

    # Optional cloud key — never required
    api_key = os.getenv('OPENAI_API_KEY')
    allow_paid = os.getenv('ALLOW_PAID_PROVIDER', 'false').lower() == 'true'
    if allow_paid and api_key and api_key != 'your-openai-api-key-here':
        print("✅ Optional cloud API key present (paid provider explicitly allowed)")
    elif allow_paid:
        print("⚠️  ALLOW_PAID_PROVIDER=true but no cloud API key configured")
    else:
        print("✅ Paid cloud AI disabled (ALLOW_PAID_PROVIDER=false) — local-first mode")

def create_directories():
    """Create necessary directories if they don't exist"""
    directories = ['static/css', 'static/js', 'templates', 'modules', 'tests']
    
    for directory in directories:
        Path(directory).mkdir(parents=True, exist_ok=True)
    
    print("✅ Directory structure verified")

def run_application():
    """Run the Flask application"""
    print("\n🚀 Starting Pingpal...")
    print("📱 Open your browser to: http://localhost:5000")
    print("🛑 Press Ctrl+C to stop the server")
    print("-" * 50)
    
    try:
        # Import and run the app
        from app import app, socketio
        from config import Config
        socketio.run(app, debug=False, host=Config.HOST, port=Config.PORT, allow_unsafe_werkzeug=True)
    except KeyboardInterrupt:
        print("\n👋 Pingpal stopped")
    except Exception as e:
        print(f"❌ Error starting application: {e}")
        sys.exit(1)

def main():
    """Main startup function"""
    print("🤖 Pingpal Startup")
    print("=" * 30)
    
    # Run checks
    check_python_version()
    check_dependencies()
    check_environment()
    create_directories()
    
    # Start the application
    run_application()

if __name__ == '__main__':
    main() 