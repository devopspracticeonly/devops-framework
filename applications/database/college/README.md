# College portal database

The authoritative schema is initialized by applications/backend/college/app.py. Fictional student profiles, five subjects each in three semesters and attendance figures are defined in demo_data.py. The Kubernetes deployment has its own PostgreSQL StatefulSet, generated database Secret and retained 1 GiB PVC.

Tables:
- users: internal ID, unique roll number, student name, programme, academic year, semester, section, salted password hash, failure/lock status;
- marks: per-student per-semester subject marks and class attendance counts;
- sessions: hashed expiring session tokens, linked to users.

No public registration or marks-editing endpoint exists. Administrator provisioning uses kubectl exec inside the app namespace, with generated credentials passed on stdin. The private local runtime/college-demo-credentials.json file is excluded from Git. It contains generated demo passwords; protect it and do not publish it. Passwords are hashed in PostgreSQL. Other existing application databases are not accessed.
