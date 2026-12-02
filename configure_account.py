"""Optional manual console configuration. Never invoked at Windows startup."""
import getpass
import campus_net


def main():
    print('Configure campus account (default carrier: China Unicom).')
    username = input('Student / staff ID: ').strip()
    password = getpass.getpass('Digital portal password (hidden): ')
    campus_net.save_account(username, password, '中国联通')
    campus_net.set_startup(True)
    print('Saved with Windows encryption. Silent startup enabled.')


if __name__ == '__main__':
    main()
