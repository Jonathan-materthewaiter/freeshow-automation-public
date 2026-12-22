#ifndef UNICODE
#define UNICODE
#endif
#ifndef _UNICODE
#define _UNICODE
#endif
#include <windows.h>
#include <wchar.h>
#include <stdio.h>

int WINAPI wWinMain(HINSTANCE instance, HINSTANCE previous, PWSTR args, int show) {
    (void)instance; (void)previous; (void)args; (void)show;
    wchar_t root[32768], python[32768], script[32768], command[65536];
    DWORD length = GetModuleFileNameW(NULL, root, 32768);
    if (!length || length >= 32768) return 1;
    wchar_t *slash = wcsrchr(root, L'\\');
    if (!slash) return 1;
    *slash = L'\0';
    if (swprintf(python, 32768, L"%ls\\python\\pythonw.exe", root) < 0 ||
        swprintf(script, 32768, L"%ls\\app\\windows\\app.py", root) < 0 ||
        swprintf(command, 65536, L"\"%ls\" \"%ls\"", python, script) < 0) return 1;
    SetEnvironmentVariableW(L"PYTHONHOME", NULL);
    SetEnvironmentVariableW(L"PYTHONPATH", NULL);
    SetEnvironmentVariableW(L"TCL_LIBRARY", NULL);
    SetEnvironmentVariableW(L"TK_LIBRARY", NULL);
    SetEnvironmentVariableW(L"PYTHONNOUSERSITE", L"1");
    SetEnvironmentVariableW(L"PYTHONUTF8", L"1");
    STARTUPINFOW startup = {0}; startup.cb = sizeof(startup);
    PROCESS_INFORMATION process = {0};
    if (!CreateProcessW(python, command, NULL, NULL, FALSE, 0, NULL, root, &startup, &process)) {
        MessageBoxW(NULL, L"FreeShow Sync konnte nicht gestartet werden. Bitte das gesamte ZIP in einen Ordner entpacken und die EXE dort öffnen.", L"FreeShow Sync", MB_OK | MB_ICONERROR);
        return 2;
    }
    CloseHandle(process.hThread); CloseHandle(process.hProcess);
    return 0;
}
