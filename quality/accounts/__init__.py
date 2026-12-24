"""People and jobs, one file per part:

- rules.py: who may manage whom
- access.py: cutting off what an account left open (new password, stopped account)
- delegation.py: «بديل الإجازات», a substitute while someone is away (its own page and permission)
- user_form.py: the form to add / edit a person
- users.py: the people list, adding / editing, switching off and deleting a person
- org.py: jobs and the organisation chart, and «فريقي» (my team)
- departments.py: the company's departments (الإدارات) that group the jobs
- password.py: changing one's password
- share.py: sending a person their sign-in details (WhatsApp)
- invite.py: invite links, for an account made without a password (the person picks one)

Everything is imported here, so urls.py keeps writing `accounts.user_list`."""
from .rules import _guard_admin, _sees_all, _outranks
from .delegation import _delegation_context, substitutes
from .access import close_account, cut_access
from .user_form import UserForm, _initial, tidy_code
from .users import user_list, user_edit, _delete_blockers, user_delete, user_toggle
from .org import _job_tree, team, org_chart, JobForm, job_edit, job_delete
from .departments import DepartmentForm, department_edit, department_delete
from .password import PasswordChange
from .share import _whatsapp_number, user_share
from .invite import invite_accept, invite_link, start_invite, user_invite
