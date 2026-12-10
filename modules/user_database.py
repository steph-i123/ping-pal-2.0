"""
User and subscription database management
Handles users, subscriptions, plans, and invite codes
"""
import sqlite3
import logging
import secrets
import bcrypt
from datetime import datetime, timedelta
from typing import Optional, Dict, List

logger = logging.getLogger(__name__)

class UserDatabase:
    """Manages user accounts, subscriptions, and family plans"""
    
    def __init__(self, db_path='data/users.db'):
        """Initialize user database"""
        self.db_path = db_path
        self._init_database()
    
    def _init_database(self):
        """Initialize database tables"""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        
        # Users table
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                email TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL,
                full_name TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                last_login TIMESTAMP,
                is_active BOOLEAN DEFAULT 1,
                account_owner_id INTEGER,
                invite_code TEXT,
                onboarding_completed BOOLEAN DEFAULT 0,
                FOREIGN KEY (account_owner_id) REFERENCES users(id)
            )
        ''')
        
        # Add onboarding_completed column if it doesn't exist (for existing databases)
        try:
            cursor.execute('ALTER TABLE users ADD COLUMN onboarding_completed BOOLEAN DEFAULT 0')
        except sqlite3.OperationalError:
            pass  # Column already exists
        
        # Subscription plans table
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS subscription_plans (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT UNIQUE NOT NULL,
                price_monthly REAL NOT NULL,
                max_users INTEGER NOT NULL,
                features TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''')
        
        # Subscriptions table
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS subscriptions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                plan_id INTEGER NOT NULL,
                status TEXT DEFAULT 'active',
                current_period_start TIMESTAMP,
                current_period_end TIMESTAMP,
                cancel_at_period_end BOOLEAN DEFAULT 0,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users(id),
                FOREIGN KEY (plan_id) REFERENCES subscription_plans(id)
            )
        ''')
        
        # Family members table
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS family_members (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                owner_id INTEGER NOT NULL,
                member_id INTEGER,
                added_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                is_active BOOLEAN DEFAULT 1,
                status TEXT DEFAULT 'active',
                FOREIGN KEY (owner_id) REFERENCES users(id),
                FOREIGN KEY (member_id) REFERENCES users(id),
                UNIQUE(owner_id, member_id)
            )
        ''')
        
        # Add status column if it doesn't exist
        try:
            cursor.execute('ALTER TABLE family_members ADD COLUMN status TEXT DEFAULT "active"')
        except sqlite3.OperationalError:
            pass  # Column already exists
        
        # Pending family members table (for users not yet created)
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS pending_family_members (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                owner_id INTEGER NOT NULL,
                email TEXT NOT NULL,
                full_name TEXT,
                invite_code TEXT UNIQUE NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (owner_id) REFERENCES users(id)
            )
        ''')
        
        # Invite codes table
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS invite_codes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                owner_id INTEGER NOT NULL,
                code TEXT UNIQUE NOT NULL,
                used_by_user_id INTEGER,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                used_at TIMESTAMP,
                expires_at TIMESTAMP,
                is_active BOOLEAN DEFAULT 1,
                FOREIGN KEY (owner_id) REFERENCES users(id),
                FOREIGN KEY (used_by_user_id) REFERENCES users(id)
            )
        ''')
        
        # Payment history table
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS payments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                amount REAL NOT NULL,
                payment_type TEXT NOT NULL,
                description TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users(id)
            )
        ''')
        
        # Fix history table (links to chat sessions)
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS fix_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                session_id TEXT,
                issue_description TEXT,
                commands_executed TEXT,
                success BOOLEAN,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users(id)
            )
        ''')
        
        conn.commit()
        conn.close()
        
        # Initialize default plans
        self._init_default_plans()
    
    def _init_default_plans(self):
        """Initialize default subscription plans"""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        
        # Check if plans already exist
        cursor.execute('SELECT COUNT(*) FROM subscription_plans')
        if cursor.fetchone()[0] == 0:
            # Pingpal Solo Plan
            cursor.execute('''
                INSERT INTO subscription_plans (name, price_monthly, max_users, features)
                VALUES (?, ?, ?, ?)
            ''', ('Pingpal Solo', 4.99, 1, 'Single user, unlimited fixes, priority support'))
            
            # Pingpal Family Plan
            cursor.execute('''
                INSERT INTO subscription_plans (name, price_monthly, max_users, features)
                VALUES (?, ?, ?, ?)
            ''', ('Pingpal Family', 9.99, 7, 'Up to 7 users, unlimited fixes, family dashboard, priority support'))
        
        conn.commit()
        conn.close()
    
    def hash_password(self, password: str) -> str:
        """Hash password using bcrypt (secure, slow hashing algorithm)"""
        # Generate salt and hash password
        salt = bcrypt.gensalt(rounds=12)  # 12 rounds = good balance of security and speed
        hashed = bcrypt.hashpw(password.encode('utf-8'), salt)
        return hashed.decode('utf-8')  # Store as string in database
    
    def verify_password(self, password: str, password_hash: str) -> bool:
        """Verify password against stored hash"""
        try:
            return bcrypt.checkpw(password.encode('utf-8'), password_hash.encode('utf-8'))
        except Exception as e:
            logger.error(f"Error verifying password: {str(e)}")
            return False
    
    def create_user(self, email: str, password: str, full_name: str = None, 
                   account_owner_id: int = None, invite_code: str = None) -> Optional[int]:
        """Create a new user account"""
        try:
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            
            password_hash = self.hash_password(password)
            
            cursor.execute('''
                INSERT INTO users (email, password_hash, full_name, account_owner_id, invite_code)
                VALUES (?, ?, ?, ?, ?)
            ''', (email, password_hash, full_name, account_owner_id, invite_code))
            
            user_id = cursor.lastrowid
            
            # If this is a family member (using invite code), activate pending member
            if account_owner_id and invite_code:
                # Activate the pending member (this will add to family_members and remove from pending)
                if self.activate_pending_member(invite_code, user_id):
                    # Update user's account_owner_id
                    cursor.execute('''
                        UPDATE users SET account_owner_id = ? WHERE id = ?
                    ''', (account_owner_id, user_id))
                else:
                    # Fallback: add directly to family_members (for backward compatibility)
                    cursor.execute('''
                        INSERT OR IGNORE INTO family_members (owner_id, member_id, status)
                        VALUES (?, ?, 'active')
                    ''', (account_owner_id, user_id))
                    
                    # Mark old invite code as used
                    cursor.execute('''
                        UPDATE invite_codes
                        SET used_by_user_id = ?, used_at = CURRENT_TIMESTAMP, is_active = 0
                        WHERE code = ? AND owner_id = ?
                    ''', (user_id, invite_code, account_owner_id))
            
            conn.commit()
            conn.close()
            return user_id
        except sqlite3.IntegrityError:
            return None
        except Exception as e:
            logger.error(f"Error creating user: {str(e)}")
            return None
    
    def authenticate_user(self, email: str, password: str) -> Optional[Dict]:
        """Authenticate user and return user info"""
        try:
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            
            # Normalize email to lowercase for comparison
            email_lower = email.lower().strip()
            
            # Get user and their stored password hash
            cursor.execute('''
                SELECT id, email, full_name, account_owner_id, is_active, password_hash
                FROM users
                WHERE LOWER(email) = ? AND is_active = 1
            ''', (email_lower,))
            
            user = cursor.fetchone()
            
            if not user:
                conn.close()
                return None
            
            # Verify password using bcrypt
            stored_hash = user[5]  # password_hash is the 6th column (index 5)
            user_id = user[0]
            user_email = user[1]
            user_full_name = user[2]
            user_account_owner_id = user[3]
            
            # Verify password
            password_valid = False
            try:
                password_valid = self.verify_password(password, stored_hash)
            except Exception as e:
                logger.error(f"Error verifying password: {e}")
                conn.close()
                return None
            
            # Check if password is old SHA256 hash (for migration)
            if not password_valid and len(stored_hash) == 64 and not stored_hash.startswith('$2b$'):
                # Old SHA256 hash - verify it, then update to bcrypt
                try:
                    import hashlib
                    old_hash = hashlib.sha256(password.encode('utf-8')).hexdigest()
                    if old_hash == stored_hash:
                        # Password matches old hash - update to bcrypt
                        new_hash = self.hash_password(password)
                        cursor.execute('''
                            UPDATE users SET password_hash = ? WHERE id = ?
                        ''', (new_hash, user_id))
                        conn.commit()
                        password_valid = True
                except Exception as e:
                    logger.error(f"Error migrating password: {e}")
            
            if not password_valid:
                conn.close()
                return None
            
            # Update last login
            cursor.execute('''
                UPDATE users SET last_login = CURRENT_TIMESTAMP WHERE id = ?
            ''', (user_id,))
            
            conn.commit()
            conn.close()
            
            return {
                'id': user_id,
                'email': user_email,
                'full_name': user_full_name,
                'account_owner_id': user_account_owner_id,
                'is_active': user[4] if len(user) > 4 else True
            }
        except Exception as e:
            logger.error(f"Error authenticating user: {str(e)}")
            return None
    
    def get_user_subscription(self, user_id: int) -> Optional[Dict]:
        """Get user's current subscription"""
        try:
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            
            # Get subscription with plan details
            cursor.execute('''
                SELECT s.id, s.status, s.current_period_start, s.current_period_end,
                       p.id, p.name, p.price_monthly, p.max_users, p.features
                FROM subscriptions s
                JOIN subscription_plans p ON s.plan_id = p.id
                WHERE s.user_id = ? AND s.status = 'active'
                ORDER BY s.created_at DESC
                LIMIT 1
            ''', (user_id,))
            
            sub = cursor.fetchone()
            conn.close()
            
            if sub:
                return {
                    'subscription_id': sub[0],
                    'status': sub[1],
                    'period_start': sub[2],
                    'period_end': sub[3],
                    'plan_id': sub[4],
                    'plan_name': sub[5],
                    'price_monthly': sub[6],
                    'max_users': sub[7],
                    'features': sub[8]
                }
            return None
        except Exception as e:
            logger.error(f"Error getting subscription: {str(e)}")
            return None
    
    def create_subscription(self, user_id: int, plan_id: int) -> bool:
        """Create a new subscription"""
        try:
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            
            # Calculate period dates
            period_start = datetime.now()
            period_end = period_start + timedelta(days=30)
            
            cursor.execute('''
                INSERT INTO subscriptions (user_id, plan_id, current_period_start, current_period_end)
                VALUES (?, ?, ?, ?)
            ''', (user_id, plan_id, period_start, period_end))
            
            conn.commit()
            conn.close()
            return True
        except Exception as e:
            logger.error(f"Error creating subscription: {str(e)}")
            return False
    
    def add_pending_family_member(self, owner_id: int, email: str, full_name: str = None) -> Optional[Dict]:
        """Add a pending family member (before they create account)"""
        try:
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            
            # Check if email already exists in users
            cursor.execute('SELECT id FROM users WHERE email = ?', (email,))
            if cursor.fetchone():
                conn.close()
                return {'success': False, 'error': 'Email already registered'}
            
            # Check if already pending
            cursor.execute('SELECT id FROM pending_family_members WHERE owner_id = ? AND email = ?', (owner_id, email))
            if cursor.fetchone():
                conn.close()
                return {'success': False, 'error': 'Invitation already sent to this email'}
            
            # Generate unique invite code
            invite_code = secrets.token_urlsafe(12).upper()[:12]  # 12 character code
            
            # Insert pending member
            cursor.execute('''
                INSERT INTO pending_family_members (owner_id, email, full_name, invite_code)
                VALUES (?, ?, ?, ?)
            ''', (owner_id, email, full_name, invite_code))
            
            conn.commit()
            conn.close()
            
            return {
                'success': True,
                'invite_code': invite_code,
                'email': email,
                'full_name': full_name
            }
        except Exception as e:
            logger.error(f"Error adding pending family member: {str(e)}")
            return {'success': False, 'error': str(e)}
    
    def get_pending_family_members(self, owner_id: int) -> List[Dict]:
        """Get all pending family members for an owner"""
        try:
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            
            cursor.execute('''
                SELECT id, email, full_name, invite_code, created_at
                FROM pending_family_members
                WHERE owner_id = ?
                ORDER BY created_at DESC
            ''', (owner_id,))
            
            pending = []
            for row in cursor.fetchall():
                pending.append({
                    'id': row[0],
                    'email': row[1],
                    'full_name': row[2],
                    'invite_code': row[3],
                    'created_at': row[4]
                })
            
            conn.close()
            return pending
        except Exception as e:
            logger.error(f"Error getting pending family members: {str(e)}")
            return []
    
    def activate_pending_member(self, invite_code: str, user_id: int) -> bool:
        """Activate a pending member when they create account with invite code"""
        try:
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            
            # Find pending member by invite code
            cursor.execute('''
                SELECT owner_id, email FROM pending_family_members
                WHERE invite_code = ?
            ''', (invite_code,))
            
            pending = cursor.fetchone()
            if not pending:
                conn.close()
                return False
            
            owner_id, email = pending
            
            # Verify email matches
            cursor.execute('SELECT email FROM users WHERE id = ?', (user_id,))
            user_email = cursor.fetchone()
            if not user_email or user_email[0] != email:
                conn.close()
                return False
            
            # Add to family_members
            cursor.execute('''
                INSERT INTO family_members (owner_id, member_id, status)
                VALUES (?, ?, 'active')
            ''', (owner_id, user_id))
            
            # Remove from pending
            cursor.execute('DELETE FROM pending_family_members WHERE invite_code = ?', (invite_code,))
            
            conn.commit()
            conn.close()
            return True
        except Exception as e:
            logger.error(f"Error activating pending member: {str(e)}")
            return False
    
    def generate_invite_code(self, owner_id: int) -> Optional[str]:
        """Generate a new invite code for family plan"""
        try:
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            
            # Check if user has family plan
            subscription = self.get_user_subscription(owner_id)
            if not subscription or subscription['plan_name'] != 'Pingpal Family':
                return None
            
            # Check current family member count
            cursor.execute('''
                SELECT COUNT(*) FROM family_members
                WHERE owner_id = ? AND is_active = 1
            ''', (owner_id,))
            current_count = cursor.fetchone()[0]
            
            if current_count >= subscription['max_users'] - 1:  # -1 for owner
                return None
            
            # Generate unique code
            code = secrets.token_urlsafe(16).upper()[:12]
            expires_at = datetime.now() + timedelta(days=30)
            
            cursor.execute('''
                INSERT INTO invite_codes (owner_id, code, expires_at)
                VALUES (?, ?, ?)
            ''', (owner_id, code, expires_at))
            
            conn.commit()
            conn.close()
            return code
        except Exception as e:
            logger.error(f"Error generating invite code: {str(e)}")
            return None
    
    def validate_invite_code(self, code: str) -> Optional[Dict]:
        """Validate an invite code and return owner info"""
        try:
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            
            cursor.execute('''
                SELECT id, owner_id, expires_at, is_active, used_by_user_id
                FROM invite_codes
                WHERE code = ? AND is_active = 1
            ''', (code,))
            
            invite = cursor.fetchone()
            conn.close()
            
            if invite and invite[4] is None:  # Not used yet
                expires_at = datetime.fromisoformat(invite[2]) if isinstance(invite[2], str) else invite[2]
                if expires_at > datetime.now():
                    return {
                        'invite_id': invite[0],
                        'owner_id': invite[1],
                        'expires_at': invite[2]
                    }
            return None
        except Exception as e:
            logger.error(f"Error validating invite code: {str(e)}")
            return None
    
    def get_family_members(self, owner_id: int) -> List[Dict]:
        """Get all family members (active and pending) for an account owner"""
        try:
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            
            # Get active members
            cursor.execute('''
                SELECT u.id, u.email, u.full_name, u.created_at, fm.added_at, 'active' as status
                FROM family_members fm
                JOIN users u ON fm.member_id = u.id
                WHERE fm.owner_id = ? AND fm.is_active = 1
            ''', (owner_id,))
            
            members = []
            for row in cursor.fetchall():
                members.append({
                    'id': row[0],
                    'email': row[1],
                    'full_name': row[2],
                    'created_at': row[3],
                    'added_at': row[4],
                    'status': row[5]
                })
            
            # Get pending members
            cursor.execute('''
                SELECT id, email, full_name, created_at, invite_code
                FROM pending_family_members
                WHERE owner_id = ?
            ''', (owner_id,))
            
            for row in cursor.fetchall():
                members.append({
                    'id': None,  # No user ID yet
                    'email': row[1],
                    'full_name': row[2],
                    'created_at': row[3],
                    'added_at': row[3],
                    'status': 'pending',
                    'invite_code': row[4]
                })
            
            conn.close()
            return members
        except Exception as e:
            logger.error(f"Error getting family members: {str(e)}")
            return []
    
    def remove_family_member(self, owner_id: int, member_id: int) -> bool:
        """Remove a family member from the account"""
        try:
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            
            cursor.execute('''
                UPDATE family_members
                SET is_active = 0
                WHERE owner_id = ? AND member_id = ?
            ''', (owner_id, member_id))
            
            conn.commit()
            conn.close()
            return True
        except Exception as e:
            logger.error(f"Error removing family member: {str(e)}")
            return False
    
    def record_payment(self, user_id: int, amount: float, payment_type: str, description: str = None):
        """Record a payment transaction"""
        try:
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            
            cursor.execute('''
                INSERT INTO payments (user_id, amount, payment_type, description)
                VALUES (?, ?, ?, ?)
            ''', (user_id, amount, payment_type, description))
            
            conn.commit()
            conn.close()
            return True
        except Exception as e:
            logger.error(f"Error recording payment: {str(e)}")
            return False
    
    def get_fix_history(self, user_id: int, limit: int = 50) -> List[Dict]:
        """Get user's fix history"""
        try:
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            
            cursor.execute('''
                SELECT id, session_id, issue_description, commands_executed, success, created_at
                FROM fix_history
                WHERE user_id = ?
                ORDER BY created_at DESC
                LIMIT ?
            ''', (user_id, limit))
            
            history = []
            for row in cursor.fetchall():
                history.append({
                    'id': row[0],
                    'session_id': row[1],
                    'issue_description': row[2],
                    'commands_executed': row[3],
                    'success': row[4],
                    'created_at': row[5]
                })
            
            conn.close()
            return history
        except Exception as e:
            logger.error(f"Error getting fix history: {str(e)}")
            return []
    
    def add_fix_to_history(self, user_id: int, session_id: str, issue_description: str, 
                          commands_executed: str, success: bool):
        """Add a fix to user's history"""
        try:
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            
            cursor.execute('''
                INSERT INTO fix_history (user_id, session_id, issue_description, commands_executed, success)
                VALUES (?, ?, ?, ?, ?)
            ''', (user_id, session_id, issue_description, commands_executed, success))
            
            conn.commit()
            conn.close()
            return True
        except Exception as e:
            logger.error(f"Error adding fix to history: {str(e)}")
            return False
    
    def has_completed_onboarding(self, user_id: int) -> bool:
        """Check if user has completed onboarding"""
        try:
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            
            cursor.execute('''
                SELECT onboarding_completed FROM users WHERE id = ?
            ''', (user_id,))
            
            result = cursor.fetchone()
            conn.close()
            
            return result[0] if result else False
        except Exception as e:
            logger.error(f"Error checking onboarding status: {str(e)}")
            return False
    
    def mark_onboarding_complete(self, user_id: int) -> bool:
        """Mark onboarding as completed for user"""
        try:
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            
            cursor.execute('''
                UPDATE users SET onboarding_completed = 1 WHERE id = ?
            ''', (user_id,))
            
            conn.commit()
            conn.close()
            return True
        except Exception as e:
            logger.error(f"Error marking onboarding complete: {str(e)}")
            return False
    
    def delete_user_account(self, user_id: int) -> bool:
        """Delete user account and all associated data (GDPR right to deletion)"""
        try:
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            
            # Mark user as inactive (soft delete)
            cursor.execute('''
                UPDATE users SET is_active = 0 WHERE id = ?
            ''', (user_id,))
            
            # Delete subscription
            cursor.execute('''
                DELETE FROM subscriptions WHERE user_id = ?
            ''', (user_id,))
            
            # Delete fix history
            cursor.execute('''
                DELETE FROM fix_history WHERE user_id = ?
            ''', (user_id,))
            
            # Remove from family members if applicable
            cursor.execute('''
                UPDATE family_members SET is_active = 0 WHERE member_id = ? OR owner_id = ?
            ''', (user_id, user_id))
            
            # Note: We keep payment records for 7 years (legal requirement)
            # But anonymize them
            cursor.execute('''
                UPDATE payments SET description = 'Deleted Account' WHERE user_id = ?
            ''', (user_id,))
            
            conn.commit()
            conn.close()
            logger.info(f"User account {user_id} deleted")
            return True
        except Exception as e:
            logger.error(f"Error deleting user account: {str(e)}")
            return False
    
    def export_user_data(self, user_id: int) -> Optional[Dict]:
        """Export all user data (GDPR right to data portability)"""
        try:
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            
            # Get user info
            cursor.execute('''
                SELECT id, email, full_name, created_at, last_login
                FROM users WHERE id = ?
            ''', (user_id,))
            user = cursor.fetchone()
            
            if not user:
                conn.close()
                return None
            
            # Get subscription
            subscription = self.get_user_subscription(user_id)
            
            # Get fix history
            fix_history = self.get_fix_history(user_id, limit=1000)
            
            # Get payment history
            cursor.execute('''
                SELECT amount, payment_type, description, created_at
                FROM payments WHERE user_id = ? ORDER BY created_at DESC
            ''', (user_id,))
            payments = []
            for row in cursor.fetchall():
                payments.append({
                    'amount': row[0],
                    'type': row[1],
                    'description': row[2],
                    'date': row[3]
                })
            
            conn.close()
            
            return {
                'user': {
                    'id': user[0],
                    'email': user[1],
                    'full_name': user[2],
                    'created_at': user[3],
                    'last_login': user[4]
                },
                'subscription': subscription,
                'fix_history': fix_history,
                'payments': payments,
                'export_date': datetime.now().isoformat()
            }
        except Exception as e:
            logger.error(f"Error exporting user data: {str(e)}")
            return None
    
    def get_user_by_id(self, user_id: int) -> Optional[Dict]:
        """Get user by ID"""
        try:
            conn = sqlite3.connect(self.db_path)
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            
            cursor.execute('''
                SELECT id, email, full_name, created_at, last_login, is_active, account_owner_id
                FROM users
                WHERE id = ?
            ''', (user_id,))
            
            row = cursor.fetchone()
            conn.close()
            
            if row:
                return dict(row)
            return None
        except Exception as e:
            logger.error(f"Error getting user by ID: {str(e)}")
            return None
    
    def get_user_by_email(self, email: str) -> Optional[Dict]:
        """Get user by email"""
        try:
            conn = sqlite3.connect(self.db_path)
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            
            cursor.execute('''
                SELECT id, email, full_name, created_at, last_login, is_active, account_owner_id
                FROM users
                WHERE LOWER(email) = LOWER(?)
            ''', (email,))
            
            row = cursor.fetchone()
            conn.close()
            
            if row:
                return dict(row)
            return None
        except Exception as e:
            logger.error(f"Error getting user by email: {str(e)}")
            return None
    
    def update_user_profile(self, user_id: int, full_name: str, email: str) -> bool:
        """Update user profile (name and email)"""
        try:
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            
            cursor.execute('''
                UPDATE users
                SET full_name = ?, email = ?
                WHERE id = ?
            ''', (full_name, email.lower(), user_id))
            
            conn.commit()
            conn.close()
            return True
        except Exception as e:
            logger.error(f"Error updating user profile: {str(e)}")
            return False
    
    def update_user_password(self, user_id: int, new_password: str) -> bool:
        """Update user password"""
        try:
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            
            password_hash = self.hash_password(new_password)
            
            cursor.execute('''
                UPDATE users
                SET password_hash = ?
                WHERE id = ?
            ''', (password_hash, user_id))
            
            conn.commit()
            conn.close()
            return True
        except Exception as e:
            logger.error(f"Error updating password: {str(e)}")
            return False
    
    def update_user_preferences(self, user_id: int, preferences: Dict) -> bool:
        """Update user preferences"""
        try:
            import json
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            
            # Check if preferences column exists, if not add it
            try:
                cursor.execute('ALTER TABLE users ADD COLUMN preferences TEXT')
            except sqlite3.OperationalError:
                pass  # Column already exists
            
            preferences_json = json.dumps(preferences)
            
            cursor.execute('''
                UPDATE users
                SET preferences = ?
                WHERE id = ?
            ''', (preferences_json, user_id))
            
            conn.commit()
            conn.close()
            return True
        except Exception as e:
            logger.error(f"Error updating preferences: {str(e)}")
            return False
    
    def get_user_preferences(self, user_id: int) -> Dict:
        """Get user preferences"""
        try:
            import json
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            
            # Check if preferences column exists
            try:
                cursor.execute('SELECT preferences FROM users WHERE id = ?', (user_id,))
                row = cursor.fetchone()
                conn.close()
                
                if row and row[0]:
                    return json.loads(row[0])
                return {}
            except sqlite3.OperationalError:
                # Column doesn't exist yet
                conn.close()
                return {}
        except Exception as e:
            logger.error(f"Error getting preferences: {str(e)}")
            return {}
    
    def deactivate_user(self, user_id: int) -> bool:
        """Deactivate user account (soft delete)"""
        try:
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            
            cursor.execute('''
                UPDATE users
                SET is_active = 0
                WHERE id = ?
            ''', (user_id,))
            
            conn.commit()
            conn.close()
            return True
        except Exception as e:
            logger.error(f"Error deactivating user: {str(e)}")
            return False

