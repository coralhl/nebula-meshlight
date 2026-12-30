const dict: Record<string, string> = {
  // Shared
  'Имя': 'Name',
  'Описание': 'Description',
  'Тип': 'Type',
  'Адрес': 'Address',
  'Группы': 'Groups',
  'Ресурс': 'Resource',
  'Группа ресурсов': 'Resource groups',
  'Вкл.': 'On',
  'да': 'yes',
  'нет': 'no',
  'Изменить': 'Edit',
  'Удалить': 'Delete',
  'Отмена': 'Cancel',
  'Сохранить': 'Save',
  'Обновить': 'Refresh',
  'Создать': 'Create',
  'Создать группу': 'Create group',
  'Включён': 'Enabled',
  'Включена': 'Enabled',

  // Resources page
  'Ресурсы': 'Resources',
  "Подсети и отдельные IP за routing peer'ами. Доступ выдаётся политиками.":
    'Subnets and individual IPs behind routing peers. Access is granted by policies.',
  'Создать ресурс': 'Create resource',
  'Список ресурсов': 'Resource list',
  'Ресурсов пока нет.': 'No resources yet.',
  'Удалить ресурс «{name}»?': 'Delete resource "{name}"?',
  'Ресурс {name} удалён': 'Resource {name} deleted',
  'Ресурс {name}': 'Resource {name}',
  'Группы ресурсов': 'Resource groups',
  'Ресурсов': 'Resources',
  'Удалить группу ресурсов «{name}»?': 'Delete resource group "{name}"?',
  'Группа ресурсов {name} удалена': 'Resource group {name} deleted',
  'Группа ресурсов {name}': 'Resource group {name}',
  'CIDR (подсеть)': 'CIDR (subnet)',
  'IP (один адрес)': 'IP (single address)',
  '— выберите peer —': '— select a peer —',
  'Групп ресурсов пока нет': 'No resource groups yet',
  'Имя группы': 'Group name',

  // Policies page
  'Политики': 'Policies',
  'Направленные правила доступа: peer-группы, ресурсы и группы ресурсов':
    'Directional access rules: peer groups, resources, and resource groups',
  'Создать политику': 'Create policy',
  'Список политик': 'Policy list',
  'Удалить политику «{name}»?': 'Delete policy "{name}"?',
  'Политика {name}': 'Policy {name}',
  'Source группа': 'Source group',
  'Dest группа': 'Destination group',
  'Тип назначения': 'Destination type',
  'Peer-группа': 'Peer group',
  '— выберите ресурс —': '— select a resource —',
  '— выберите группу —': '— select a group —',
  'Протокол': 'Protocol',
  'Порты (через запятую, можно диапазоны)': 'Ports (comma-separated, ranges allowed)',

  // Routes page
  'Exit node (0.0.0.0/0) через gateway peer': 'Exit node (0.0.0.0/0) via gateway peer',
  'Создать exit node': 'Create exit node',
  'Список exit nodes': 'Exit node list',
  'все peer’ы': 'all peers',
  'Удалить маршрут «{name}»?': 'Delete route "{name}"?',
  'Маршрут {name}': 'Route {name}',
  'Группы распространения (обязательно)': 'Distribution groups (required)',

  // DNS page
  'Алиасы и A-записи в домене сети': 'Aliases and A records in the network domain',
  'У сети не задан DNS-домен. Задайте его в разделе':
    'The network has no DNS domain set. Set it in the',
  'Сети': 'Networks',
  'Домен сети:': 'Network domain:',
  "Имена peer'ов резолвятся автоматически как": 'Peer names resolve automatically as',
  'Создать DNS-запись': 'Create DNS record',
  'Список записей': 'Record list',
  'Значение': 'Value',
  'Удалить DNS-запись «{name}»?': 'Delete DNS record "{name}"?',
  'DNS-запись {name}': 'DNS record {name}',
  'Имя (метка)': 'Name (label)',
  'Указывает на': 'Points to',
  'IP-адрес': 'IP address',
  'Создать запись': 'Create record',

  // Groups page
  'Группы попадают в сертификаты и используются в политиках и маршрутах':
    'Groups are included in certificates and used in policies and routes',
  'Список групп': 'Group list',
  'Удалить группу «{name}»?': 'Delete group "{name}"?',
  'Группа {name}': 'Group {name}',
}

export default dict
