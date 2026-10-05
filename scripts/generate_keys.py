"""
StripeInsights Script: Generate Any Key needed for the system

Easy to run + Comes with predefined prefixes
"""

import secrets

from typing import Literal


def generate_key(
    type: Literal['master', 'admin'] | None = None
):
    
    key = secrets.token_urlsafe(32)  # safer than hex

    if isinstance(type, str):
        type = type.lower()


    match type:
        case 'master' | '1' :
            return f'st_ins_master_{key}'
        
        case 'admin' | '2' :
            return f'st_ins_admin_{key}'

        # default
        case _: 
            return f'st_ins_{key}'




if __name__ == '__main__':
    type = input(""" Key Types:
    1. Master
    2. Admin
    3. Other (default)

    Enter: """)

    print(generate_key(type=type))