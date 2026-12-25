"""Database seed script: initializes tables, bootstrap admin, sample subjects,
approved questions (Easy/Medium/Hard), sample students, and a published quiz.

Usage:
    python database/seed_data.py
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

from app.auth.security import hash_password  # noqa: E402
from app.config import get_settings  # noqa: E402
from app.database import SessionLocal, init_db  # noqa: E402
from app.models import (  # noqa: E402
    Admin,
    AnswerOption,
    AppSetting,
    Question,
    Quiz,
    QuizQuestion,
    Student,
    Subject,
    Topic,
)

SAMPLE_QUESTIONS = [
    # Easy (6)
    ("Cloud Architecture", "Virtualization", "Easy", "What is virtualization in cloud computing?",
     "Creating virtual versions of physical resources like servers or storage", "Manually wiring extra network switches", "Compressing images for websites", "Deleting unused operating system logs", "A",
     "Virtualization abstracts physical hardware into multiple isolated virtual machines or resources."),
    ("Cloud Architecture", "Virtualization", "Easy", "Which software layer creates and manages virtual machines?",
     "Compiler", "Hypervisor", "Spreadsheet", "DNS Resolver", "B",
     "A hypervisor (Virtual Machine Monitor) allocates CPU, RAM, and storage to guest VMs."),
    ("Cloud Architecture", "Virtualization", "Easy", "Which cloud service model provides ready-to-use software over the internet?",
     "IaaS", "PaaS", "SaaS", "HaaS", "C",
     "Software as a Service (SaaS) delivers fully managed applications via the browser."),
    ("Cloud Architecture", "Virtualization", "Easy", "What does elasticity in cloud computing mean?",
     "Running only on desktop computers", "Encrypting email attachments", "Manually replacing hard drives", "Automatically scaling resources up or down based on demand", "D",
     "Elasticity lets cloud workloads dynamically expand or shrink resources to match traffic."),
    ("Cloud Architecture", "Virtualization", "Easy", "Which of these is a well-known Type-1 (bare-metal) hypervisor?",
     "VMware ESXi", "Notepad++", "Mozilla Firefox", "VLC Media Player", "A",
     "VMware ESXi runs directly on physical host hardware as a bare-metal hypervisor."),
    ("Cloud Architecture", "Virtualization", "Easy", "What is a key benefit of server virtualization for data centers?",
     "Higher electricity bills per idle server", "Improved hardware utilization and consolidation", "Zero need for backups", "Eliminating all network traffic", "B",
     "Running multiple VMs on one physical host maximizes hardware utilization."),
    # Medium (5)
    ("Cloud Architecture", "Virtualization", "Medium", "What distinguishes a Type-1 hypervisor from a Type-2 hypervisor?",
     "Type-1 requires a desktop browser plugin", "Type-2 cannot run Linux guests", "Type-1 runs directly on hardware while Type-2 runs on a host OS", "Type-1 supports only one VM at a time", "C",
     "Bare-metal (Type-1) hypervisors skip the host OS layer for lower overhead and better performance."),
    ("Cloud Architecture", "Virtualization", "Medium", "How do containers differ from traditional virtual machines?",
     "Containers each bundle a full guest operating system kernel", "Containers share the host OS kernel and are lighter weight", "Containers require physical servers per app", "Containers cannot run on cloud platforms", "B",
     "Containers isolate user-space processes while sharing the host kernel, starting much faster than VMs."),
    ("Cloud Architecture", "Virtualization", "Medium", "What is live migration of a virtual machine?",
     "Moving a running VM between physical hosts with minimal downtime", "Deleting a VM snapshot permanently", "Converting a VM into a PDF document", "Rebooting all routers in a rack", "A",
     "Live migration transfers memory and execution state across hosts while keeping services online."),
    ("Cloud Architecture", "Virtualization", "Medium", "In cloud storage, what is the purpose of snapshots?",
     "To slow down disk writes", "To permanently erase volume metadata", "To expose private keys publicly", "To capture point-in-time backups for quick recovery", "D",
     "Snapshots preserve disk state at a moment in time so systems can roll back or clone rapidly."),
    ("Cloud Architecture", "Virtualization", "Medium", "Which technology enforces CPU, memory, and I/O limits for Linux containers?",
     "HTML tables", "Control groups (cgroups)", "CSS flexbox", "SMTP relays", "B",
     "Linux cgroups meter and limit hardware resources allocated to container processes."),
    # Hard (4)
    ("Cloud Architecture", "Virtualization", "Hard", "What is the primary security risk of multi-tenant virtualization if a hypervisor vulnerability exists?",
     "Slightly slower CSS animations", "Automatic password strength upgrades", "VM escape allowing a compromised guest to access the host or other VMs", "Improved network firewall rules", "C",
     "A VM escape breaks guest-to-host isolation, jeopardizing all co-located tenants."),
    ("Cloud Architecture", "Virtualization", "Hard", "Why does memory overcommitment require mechanisms like ballooning or page sharing?",
     "Physical RAM is finite, so hypervisors must reclaim unused guest pages safely", "CPUs cannot perform integer arithmetic otherwise", "Guest OS kernels automatically disable swap", "Cloud providers forbid virtual NICs", "A",
     "Memory ballooning and deduplication prevent thrashing when allocated VM RAM exceeds physical RAM."),
    ("Cloud Architecture", "Virtualization", "Hard", "Which hardware extension accelerates nested virtualization and guest instruction execution on x86?",
     "HDMI ARC", "Intel VT-x / AMD-V", "USB 2.0", "Bluetooth LE", "B",
     "Intel VT-x and AMD-V add privileged root/non-root execution modes for efficient virtualization."),
    ("Cloud Architecture", "Virtualization", "Hard", "In distributed cloud architectures, why is SR-IOV used for network-intensive VMs?",
     "It replaces TLS encryption", "It disables routing tables", "It converts fiber into Wi-Fi", "It lets VMs share a physical NIC directly, bypassing hypervisor packet switching overhead", "D",
     "SR-IOV exposes virtual functions directly to guests for near-native throughput and lower latency."),
]


def seed():
    init_db()
    cfg = get_settings()
    db = SessionLocal()
    try:
        # 1. Admin
        admin = db.query(Admin).filter(Admin.username == cfg.DEFAULT_ADMIN_USERNAME).first()
        if not admin:
            admin = Admin(
                username=cfg.DEFAULT_ADMIN_USERNAME,
                email=cfg.DEFAULT_ADMIN_EMAIL,
                full_name=cfg.DEFAULT_ADMIN_FULL_NAME,
                password_hash=hash_password(cfg.DEFAULT_ADMIN_PASSWORD),
                is_active=True,
            )
            db.add(admin)
            db.flush()
            print(f"[OK] Created Admin: username='{cfg.DEFAULT_ADMIN_USERNAME}'")
        else:
            print(f"[SKIP] Admin '{cfg.DEFAULT_ADMIN_USERNAME}' already exists")

        # 2. Setting
        if not db.query(AppSetting).filter(AppSetting.setting_key == "institution_name").first():
            db.add(AppSetting(setting_key="institution_name", setting_value=cfg.APP_NAME))

        # 3. Subject & Topic
        subj = db.query(Subject).filter(Subject.name == "Cloud Computing").first()
        if not subj:
            subj = Subject(name="Cloud Computing", code="CS401", description="Cloud architecture, virtualization, and distributed systems.")
            db.add(subj)
            db.flush()

        topic = db.query(Topic).filter(Topic.subject_id == subj.id, Topic.name == "Virtualization").first()
        if not topic:
            topic = Topic(subject_id=subj.id, unit_name="Cloud Architecture", name="Virtualization", subtopic="Hypervisors & Containers")
            db.add(topic)
            db.flush()

        # 4. Questions (15 approved questions for rich randomization)
        q_ids = []
        for unit, top, diff, text, a, b, c, d, correct, exp in SAMPLE_QUESTIONS:
            existing = db.query(Question).filter(Question.question_text == text).first()
            if existing:
                q_ids.append(existing.id)
                continue
            q = Question(
                subject_id=subj.id,
                topic_id=topic.id,
                unit_name=unit,
                question_text=text,
                question_type="MCQ",
                difficulty=diff,
                explanation=exp,
                language="English",
                source="manual",
                is_approved=True,
                is_active=True,
                approved_by_admin_id=admin.id,
                created_by_admin_id=admin.id,
            )
            db.add(q)
            db.flush()
            for lbl, opt_txt in (("A", a), ("B", b), ("C", c), ("D", d)):
                db.add(AnswerOption(question_id=q.id, option_label=lbl, option_text=opt_txt, is_correct=(lbl == correct)))
            q_ids.append(q.id)
        print(f"[OK] Verified {len(q_ids)} approved Cloud Computing questions")

        # 5. Sample Students (Admin-created)
        sample_students = [
            ("STU-CSE-2026-0001", "Aarav Kumar", "REG2026001", "aarav@example.edu", "CSE", "2026", "A", "Student@123"),
            ("STU-CSE-2026-0002", "Priya Sharma", "REG2026002", "priya@example.edu", "CSE", "2026", "A", "Student@123"),
            ("STU-CSE-2026-0003", "Rohan Patel", "REG2026003", "rohan@example.edu", "CSE", "2026", "B", "Student@123"),
        ]
        for sid, name, reg, email, dept, yr, sec, pw in sample_students:
            if not db.query(Student).filter(Student.student_id == sid).first():
                db.add(
                    Student(
                        student_id=sid,
                        full_name=name,
                        register_number=reg,
                        email=email,
                        department=dept,
                        year=yr,
                        section=sec,
                        password_hash=hash_password(pw),
                        is_active=True,
                        created_by_admin_id=admin.id,
                    )
                )
        print("[OK] Verified 3 sample student accounts (STU-CSE-2026-0001..0003)")

        # 6. Sample Published Quiz (draws 10 randomized questions from pool of 15)
        quiz = db.query(Quiz).filter(Quiz.title == "Cloud Architecture & Virtualization Quiz").first()
        if not quiz:
            quiz = Quiz(
                title="Cloud Architecture & Virtualization Quiz",
                description="Covers virtualization fundamentals, hypervisors, containers, and cloud security.",
                instructions="10 randomized MCQs drawn from a 15-question bank. You have 10 minutes once you click Start Quiz.",
                subject_id=subj.id,
                topic_id=topic.id,
                total_questions=10,
                duration_minutes=10,
                max_marks=10.0,
                negative_marks=0.0,
                pass_percentage=40.0,
                is_published=True,
                is_active=True,
                randomize_questions=True,
                randomize_options=True,
                allow_review=True,
                allow_retakes=False,
                assign_to_all=True,
                created_by_admin_id=admin.id,
            )
            db.add(quiz)
            db.flush()
            for idx, qid in enumerate(q_ids):
                db.add(QuizQuestion(quiz_id=quiz.id, question_id=qid, marks=1.0, sort_order=idx))
            print(f"[OK] Created published quiz '{quiz.title}' (pool={len(q_ids)}, pick=10)")

        db.commit()
        print("\nSeed complete!")
        print(f"  Admin Login   -> username: {cfg.DEFAULT_ADMIN_USERNAME} | password: {cfg.DEFAULT_ADMIN_PASSWORD}")
        print("  Student Login -> student_id: STU-CSE-2026-0001 | password: Student@123")
    finally:
        db.close()


if __name__ == "__main__":
    seed()
